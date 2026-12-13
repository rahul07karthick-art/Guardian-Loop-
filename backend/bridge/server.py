"""Small authenticated event bridge for local Guardian Shield AI demos."""

import asyncio
import base64
import time
import hashlib
import secrets
import hmac
import json
import os
import sqlite3
import uuid
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, WebSocket, WebSocketDisconnect, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jsonschema import Draft202012Validator, FormatChecker, ValidationError
from pydantic import BaseModel, ConfigDict, Field
from .alert_crypto import decrypt_alert, encrypt_alert, redact_evidence

ROOT = Path(__file__).resolve().parents[2]
DB_PATH = Path(os.getenv("DATABASE_PATH", str(ROOT / "backend" / "guardian.db")))
if not DB_PATH.is_absolute():
    DB_PATH = ROOT / DB_PATH
DB_PATH.parent.mkdir(parents=True, exist_ok=True)
bearer = HTTPBearer(auto_error=False)
clients: dict[str, set[WebSocket]] = {"elderly": set(), "guardian": set(), "ai": set()}
active_sessions: dict[str, dict[str, Any]] = {}
validators = {
    kind: Draft202012Validator(json.loads((ROOT / "contracts" / filename).read_text()), format_checker=FormatChecker())
    for kind, filename in {
        "transcript": "transcript_event.schema.json",
        "audio_chunk": "audio_chunk.schema.json",
        "risk_update": "risk_event.schema.json",
        "guardian_command": "guardian_command.schema.json",
        "guardian_command_result": "guardian_command_result.schema.json",
    }.items()
}
class PairRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pairing_code: str = Field(min_length=8, max_length=128)
    device_id: str = Field(min_length=1, max_length=128)


class SessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: str = Field(min_length=1, max_length=128)


class SettingsUnlockRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    unlock_code: str = Field(min_length=16, max_length=128)


@contextmanager
def connect_db():
    db = sqlite3.connect(DB_PATH)
    db.execute("CREATE TABLE IF NOT EXISTS sessions (session_id TEXT PRIMARY KEY, state TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS guardian_outbox (event_id TEXT PRIMARY KEY, envelope TEXT NOT NULL, expires_at REAL NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS websocket_tickets (token_hash TEXT PRIMARY KEY, expires_at REAL NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS enrollment (code_hash TEXT PRIMARY KEY, expires_at REAL NOT NULL, consumed INTEGER NOT NULL DEFAULT 0)")
    db.execute("CREATE TABLE IF NOT EXISTS incidents (event_id TEXT PRIMARY KEY, session_id TEXT NOT NULL, created_at TEXT NOT NULL, risk_level TEXT NOT NULL, payload TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS guardian_alert_state (session_id TEXT PRIMARY KEY, last_alert_at REAL, last_alert_score INTEGER, previous_signals TEXT NOT NULL DEFAULT '[]')")
    db.execute("CREATE TABLE IF NOT EXISTS device_credentials (device_id TEXT PRIMARY KEY, token_hash TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS processed_messages (message_id TEXT PRIMARY KEY)")
    db.execute("CREATE TABLE IF NOT EXISTS pairing_state (id INTEGER PRIMARY KEY CHECK (id = 1), used INTEGER NOT NULL, bootstrap_disabled INTEGER NOT NULL DEFAULT 0)")
    if "consumed" not in {row[1] for row in db.execute("PRAGMA table_info(enrollment)")}:
        db.execute("ALTER TABLE enrollment ADD COLUMN consumed INTEGER NOT NULL DEFAULT 0")
    if "bootstrap_disabled" not in {row[1] for row in db.execute("PRAGMA table_info(pairing_state)")}:
        db.execute("ALTER TABLE pairing_state ADD COLUMN bootstrap_disabled INTEGER NOT NULL DEFAULT 0")
    db.execute("CREATE TABLE IF NOT EXISTS bridge_identity (id INTEGER PRIMARY KEY CHECK (id = 1), installation_id TEXT NOT NULL)")
    db.execute("INSERT OR IGNORE INTO bridge_identity VALUES (1, ?)", (str(uuid.uuid4()),))
    db.execute("CREATE TABLE IF NOT EXISTS settings_grants (code_hash TEXT PRIMARY KEY, expires_at REAL NOT NULL, device_token_hash TEXT NOT NULL)")
    db.commit()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def save_session(session_id: str):
    with connect_db() as db:
        db.execute("INSERT OR REPLACE INTO sessions VALUES (?, ?)", (session_id, json.dumps(active_sessions[session_id])))


HIGH_SEVERITY_ALERT_SIGNALS = {"OTP_SOLICITATION", "PIN_SOLICITATION", "S03", "S11"}


def should_deliver_guardian_alert(event: dict[str, Any], state: dict[str, Any] | None, now: float) -> bool:
    if not event["alert_triggered"] or event["risk_score"] < 70:
        return False
    if state is None or state["last_alert_at"] is None:
        return True
    if event.get("alert_priority", "NORMAL") == "URGENT":
        return True
    last_score = state["last_alert_score"]
    if last_score is not None and event["risk_score"] - last_score >= 20:
        return True
    current_signals = {item["signal"] for item in event["triggered_signals"]}
    previous_signals = state["previous_signals"]
    if (current_signals - previous_signals) & HIGH_SEVERITY_ALERT_SIGNALS:
        return True
    return now - state["last_alert_at"] >= 60


def constant_time_match(provided: str | None, expected: str | None) -> bool:
    return bool(provided and expected and hmac.compare_digest(provided.encode(), expected.encode()))


def valid_token(role: str, token: str | None) -> bool:
    if role == "elderly":
        if not token:
            return False
        with connect_db() as db:
            row = db.execute("SELECT token_hash FROM device_credentials LIMIT 1").fetchone()
        return bool(row and hmac.compare_digest(hashlib.sha256(token.encode()).hexdigest(), row[0]))
    return constant_time_match(token, os.getenv(f"{role.upper()}_TOKEN"))


async def require_role(role: str, credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> str:
    if credentials is None:
        raise HTTPException(status_code=401, detail="Bearer token required")
    if not valid_token(role, credentials.credentials):
        raise HTTPException(status_code=403, detail="Invalid device credential")
    return role


def role_dependency(role: str):
    async def check(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> str:
        return await require_role(role, credentials)
    return check


@asynccontextmanager
async def lifespan(_: FastAPI):
    with connect_db() as db:
        active_sessions.clear()
        active_sessions.update({row[0]: json.loads(row[1]) for row in db.execute("SELECT session_id, state FROM sessions")})
        code = os.getenv("PAIRING_CODE")
        disabled = db.execute("SELECT bootstrap_disabled FROM pairing_state WHERE id = 1").fetchone()
        if code and not (disabled and disabled[0]):
            db.execute("INSERT OR IGNORE INTO enrollment (code_hash, expires_at) VALUES (?, ?)", (hashlib.sha256(code.encode()).hexdigest(), time.time() + 300))
        # Existing plaintext prototype incidents are sanitized and encrypted before serving.
        for event_id, raw in db.execute("SELECT event_id, payload FROM incidents").fetchall():
            event = json.loads(raw)
            if event.get("event_type") == "risk_update":
                db.execute("UPDATE incidents SET payload = ? WHERE event_id = ?", (json.dumps(encrypt_alert(redact_evidence(event))), event_id))
    yield


app = FastAPI(title="Guardian Shield AI Bridge", version="0.1.0", lifespan=lifespan)


@app.exception_handler(RequestValidationError)
async def sanitized_validation_error(_: Request, __: RequestValidationError) -> JSONResponse:
    return JSONResponse(status_code=422, content={"detail": "Invalid request"})


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "mode": "local"}


@app.post("/api/v1/pair")
async def pair(request: PairRequest) -> dict[str, str]:
    token = secrets.token_urlsafe(32)
    with connect_db() as db:
        code_hash = hashlib.sha256(request.pairing_code.encode()).hexdigest()
        if constant_time_match(request.pairing_code, os.getenv("PAIRING_CODE")):
            db.execute("INSERT OR IGNORE INTO pairing_state (id, used) VALUES (1, 0)")
            disabled = db.execute("SELECT bootstrap_disabled FROM pairing_state WHERE id = 1").fetchone()[0]
            if not disabled:
                db.execute("INSERT OR IGNORE INTO enrollment (code_hash, expires_at) VALUES (?, ?)", (code_hash, time.time() + 300))
        row = db.execute("SELECT expires_at, consumed FROM enrollment WHERE code_hash = ?", (code_hash,)).fetchone()
        if not row or row[0] <= time.time() or row[1]:
            raise HTTPException(status_code=403, detail="Pairing code is invalid, expired, or already used")
        if constant_time_match(request.pairing_code, os.getenv("PAIRING_CODE")):
            db.execute("INSERT OR IGNORE INTO pairing_state (id, used) VALUES (1, 0)")
            used = db.execute("SELECT used FROM pairing_state WHERE id = 1").fetchone()[0]
            if used:
                raise HTTPException(status_code=403, detail="Pairing code is invalid, expired, or already used")
            db.execute("UPDATE pairing_state SET used = 1 WHERE id = 1")
        changed = db.execute("UPDATE enrollment SET consumed = 1 WHERE code_hash = ? AND expires_at > ? AND consumed = 0", (code_hash, time.time())).rowcount
        if changed != 1:
            raise HTTPException(status_code=403, detail="Pairing code is invalid, expired, or already used")
        db.execute("DELETE FROM device_credentials")
        db.execute("INSERT INTO device_credentials VALUES (?, ?)", (request.device_id, hashlib.sha256(token.encode()).hexdigest()))
        db.execute("DELETE FROM settings_grants")
    for ws in tuple(clients["elderly"]):
        try:
            await ws.close(code=4403, reason="credentials rotated")
        except Exception:
            pass
        clients["elderly"].discard(ws)
    return {"status": "paired", "device_id": request.device_id, "device_token": token}


@app.post("/api/v1/guardian/enrollment")
async def issue_enrollment(_: str = Depends(role_dependency("guardian"))) -> dict[str, Any]:
    code = secrets.token_urlsafe(24)
    now = time.time()
    with connect_db() as db:
        db.execute("INSERT OR IGNORE INTO pairing_state (id, used) VALUES (1, 0)")
        db.execute("UPDATE pairing_state SET bootstrap_disabled = 1 WHERE id = 1")
        db.execute("UPDATE enrollment SET expires_at = 0 WHERE consumed = 0")
        db.execute("INSERT INTO enrollment (code_hash, expires_at) VALUES (?, ?)", (hashlib.sha256(code.encode()).hexdigest(), now + 300))
    return {"pairing_code": code, "expires_in": 300}


@app.post("/api/v1/guardian/settings-unlock")
async def issue_settings_unlock(_: str = Depends(role_dependency("guardian"))) -> dict[str, Any]:
    code = secrets.token_urlsafe(24)
    with connect_db() as db:
        device = db.execute("SELECT token_hash FROM device_credentials LIMIT 1").fetchone()
        if not device:
            raise HTTPException(status_code=409, detail="No paired device")
        db.execute("DELETE FROM settings_grants")
        db.execute("INSERT INTO settings_grants VALUES (?, ?, ?)", (hashlib.sha256(code.encode()).hexdigest(), time.time() + 300, device[0]))
    return {"unlock_code": code, "expires_in": 300}


@app.post("/api/v1/settings/unlock")
async def redeem_settings_unlock(request: SettingsUnlockRequest, _: str = Depends(role_dependency("elderly"))) -> dict[str, Any]:
    code_hash = hashlib.sha256(request.unlock_code.encode()).hexdigest()
    with connect_db() as db:
        device = db.execute("SELECT token_hash FROM device_credentials LIMIT 1").fetchone()
        if not device:
            raise HTTPException(status_code=403, detail="Settings grant invalid or expired")
        changed = db.execute("DELETE FROM settings_grants WHERE code_hash = ? AND expires_at > ? AND device_token_hash = ?", (code_hash, time.time(), device[0])).rowcount
        if changed != 1:
            raise HTTPException(status_code=403, detail="Settings grant invalid or expired")
    return {"status": "unlocked", "expires_in": 300}


@app.post("/api/v1/session/start")
async def start_session(request: SessionRequest, _: str = Depends(role_dependency("elderly"))) -> dict[str, str]:
    if active_sessions and request.session_id not in active_sessions:
        raise HTTPException(status_code=409, detail="End the existing session first")
    active_sessions.setdefault(request.session_id, {"started_at": datetime.now(timezone.utc).isoformat(), "status": "active"})
    save_session(request.session_id)
    return {"session_id": request.session_id, "status": "active"}


@app.post("/api/v1/session/end")
async def end_session(request: SessionRequest, _: str = Depends(role_dependency("elderly"))) -> dict[str, str]:
    active_sessions.pop(request.session_id, None)
    with connect_db() as db:
        db.execute("DELETE FROM sessions WHERE session_id = ?", (request.session_id,))
        db.execute("DELETE FROM guardian_alert_state WHERE session_id = ?", (request.session_id,))
    await broadcast("ai", {"event_type": "session_ended", "session_id": request.session_id})
    return {"session_id": request.session_id, "status": "ended"}


@app.get("/api/v1/session/status")
async def session_status(_: str = Depends(role_dependency("elderly"))) -> dict[str, Any]:
    with connect_db() as db:
        installation_id = db.execute("SELECT installation_id FROM bridge_identity WHERE id = 1").fetchone()[0]
    return {"sessions": active_sessions, "ai_connected": bool(clients["ai"]), "guardian_connected": bool(clients["guardian"]), "installation_id": installation_id}


@app.get("/api/v1/incidents")
async def incidents(_: str = Depends(role_dependency("guardian"))) -> list[dict[str, Any]]:
    with connect_db() as db:
        rows = db.execute("SELECT payload FROM incidents ORDER BY created_at DESC LIMIT 100").fetchall()
    return [json.loads(row[0]) for row in rows]


@app.get("/api/v1/guardian/sessions")
async def guardian_sessions(_: str = Depends(role_dependency("guardian"))) -> dict[str, list[dict[str, str]]]:
    return {"sessions": [{"session_id": session_id, "status": state.get("status", "active")} for session_id, state in active_sessions.items()]}


@app.post("/api/v1/guardian/ws-ticket")
async def websocket_ticket(_: str = Depends(role_dependency("guardian"))) -> dict[str, Any]:
    token = secrets.token_urlsafe(32)
    with connect_db() as db:
        db.execute("DELETE FROM websocket_tickets WHERE expires_at < ?", (time.time(),))
        db.execute("INSERT INTO websocket_tickets VALUES (?, ?)", (hashlib.sha256(token.encode()).hexdigest(), time.time() + 30))
    return {"ticket": token, "expires_in": 30}


async def authorized_ws(ws: WebSocket, role: str) -> bool:
    supplied = ws.headers.get("authorization", "").removeprefix("Bearer ")
    ticket_ok = False
    ticket = ws.query_params.get("ticket") if hasattr(ws, "query_params") else None
    if role == "guardian" and ticket:
        with connect_db() as db:
            ticket_ok = db.execute("DELETE FROM websocket_tickets WHERE token_hash = ? AND expires_at > ?", (hashlib.sha256(ticket.encode()).hexdigest(), time.time())).rowcount == 1
    if not ticket_ok and not valid_token(role, supplied):
        await ws.close(code=4403, reason="unauthorized")
        return False
    return True


async def broadcast(role: str, payload: dict[str, Any]) -> int:
    stale = []
    sent = 0
    for ws in tuple(clients[role]):
        if role == "elderly" and not valid_token(role, ws.headers.get("authorization", "").removeprefix("Bearer ")):
            stale.append(ws)
            continue
        try:
            await asyncio.wait_for(ws.send_json(payload), timeout=2)
            sent += 1
        except Exception:
            stale.append(ws)
    for ws in stale:
        clients[role].discard(ws)
    return sent


def device_connected() -> bool:
    return any(valid_token("elderly", ws.headers.get("authorization", "").removeprefix("Bearer ")) for ws in tuple(clients["elderly"]))


async def event_socket(ws: WebSocket, role: str) -> None:
    if not await authorized_ws(ws, role):
        return
    await ws.accept()
    clients[role].add(ws)
    try:
        if role == "guardian":
            with connect_db() as db:
                db.execute("DELETE FROM guardian_outbox WHERE expires_at <= ?", (time.time(),))
                rows = db.execute("SELECT envelope FROM guardian_outbox ORDER BY rowid LIMIT 100").fetchall()
            await ws.send_json({"event_type": "guardian_ready", "recovery_count": len(rows)})
            for row in rows:
                await ws.send_json(json.loads(row[0]))
        if role == "elderly":
            with connect_db() as db:
                row = db.execute("SELECT payload FROM incidents ORDER BY created_at DESC LIMIT 1").fetchone()
            latest = decrypt_alert(json.loads(row[0])) if row else None
            if latest and latest["session_id"] not in active_sessions:
                latest = None
            await ws.send_json({"event_type": "connection_state", "sessions": active_sessions, "latest_risk": latest})
        while True:
            try:
                event = await ws.receive_json()
            except (ValueError, UnicodeError, TypeError, KeyError):
                await ws.send_json({"event_type": "error", "detail": "Invalid JSON"})
                continue
            if role == "elderly":
                current_token = ws.headers.get("authorization", "").removeprefix("Bearer ")
                if not valid_token(role, current_token):
                    await ws.close(code=4403, reason="credentials rotated")
                    return
            if not isinstance(event, dict) or event.get("schema_version") != "1.0":
                await ws.send_json({"event_type": "error", "detail": "Invalid event envelope"})
                continue
            event_type = event.get("event_type")
            allowed = {"ai": {"risk_update", "transcript"}, "elderly": {"transcript", "audio_chunk"}, "guardian": {"guardian_command"}}
            if not isinstance(event_type, str) or event_type not in allowed[role]:
                await ws.send_json({"event_type": "error", "detail": "Event not allowed for this role"})
                continue
            try:
                validators[event_type].validate(event)
                timestamp = datetime.fromisoformat(event["timestamp"].replace("Z", "+00:00"))
                if abs((datetime.now(timezone.utc) - timestamp).total_seconds()) > 300:
                    raise ValueError("Expired event")
                session = active_sessions.get(event["session_id"])
                historical_ack = role == "guardian" and event.get("action") == "ACKNOWLEDGE_ALERT"
                if historical_ack:
                    with connect_db() as db:
                        historical_ack = db.execute("SELECT 1 FROM incidents WHERE session_id = ?", (event["session_id"],)).fetchone() is not None
                if session is None and not historical_ack:
                    raise ValueError("Inactive session")
                if role == "guardian" and event["issued_by"] != os.getenv("GUARDIAN_ID", "guardian_001"):
                    raise ValueError("Unauthorized guardian")
                if event_type == "audio_chunk":
                    audio = base64.b64decode(event["audio_base64"], validate=True)
                    if not audio or len(audio) > 32000 or len(audio) % 2:
                        raise ValueError("Invalid PCM chunk")
                    if event["sequence"] <= session.get("audio_sequence", 0):
                        raise ValueError("Duplicate audio")
                    if not clients["ai"]:
                        raise ValueError("AI processor unavailable")
                    session["audio_sequence"] = event["sequence"]
                    save_session(event["session_id"])
                if event_type == "transcript":
                    sequence_key = "ai_transcript_sequence" if role == "ai" else "sequence"
                    if event["sequence"] <= session.get(sequence_key, 0):
                        raise ValueError("Duplicate or out-of-order transcript")
                    session[sequence_key] = event["sequence"]
                    save_session(event["session_id"])
                if event_type == "guardian_command":
                    with connect_db() as db:
                        inserted = db.execute("INSERT OR IGNORE INTO processed_messages VALUES (?)", (event["command_id"],)).rowcount
                        if inserted and event["action"] == "ACKNOWLEDGE_ALERT":
                            db.execute("DELETE FROM guardian_outbox WHERE event_id IN (SELECT event_id FROM incidents WHERE session_id = ?)", (event["session_id"],))
                    if not inserted:
                        raise ValueError("Duplicate command")
            except (ValidationError, ValueError):
                # Never reflect input values: validation errors may contain sensitive text.
                await ws.send_json({"event_type": "error", "detail": "Invalid, expired, duplicate, or unauthorized event"})
                continue
            if role == "ai" and event_type == "transcript":
                await broadcast("elderly", event)
            elif role == "ai" and event_type == "risk_update":
                event_id = event.get("event_id")
                session_id = event.get("session_id")
                if not isinstance(event_id, str) or not isinstance(session_id, str):
                    await ws.send_json({"event_type": "error", "detail": "Risk event requires event_id and session_id"})
                    continue
                try:
                    event = redact_evidence(event)
                    envelope = encrypt_alert(event)
                except ValueError:
                    await ws.send_json({"event_type": "error", "detail": "Guardian encryption is not provisioned"})
                    continue
                alert_time = time.time()
                signal_ids = {item["signal"] for item in event["triggered_signals"]}
                with connect_db() as db:
                    inserted = db.execute("INSERT OR IGNORE INTO incidents VALUES (?, ?, ?, ?, ?)", (event_id, session_id, event.get("timestamp", datetime.now(timezone.utc).isoformat()), str(event.get("risk_level", "UNKNOWN")), json.dumps(envelope))).rowcount
                    if inserted:
                        row = db.execute("SELECT last_alert_at, last_alert_score, previous_signals FROM guardian_alert_state WHERE session_id = ?", (session_id,)).fetchone()
                        delivery_state = None if row is None else dict(last_alert_at=row[0], last_alert_score=row[1], previous_signals=set(json.loads(row[2])))
                        deliver_alert = should_deliver_guardian_alert(event, delivery_state, alert_time)
                        last_alert_at = alert_time if deliver_alert else (row[0] if row else None)
                        last_alert_score = event["risk_score"] if deliver_alert else (row[1] if row else None)
                        db.execute("INSERT OR REPLACE INTO guardian_alert_state VALUES (?, ?, ?, ?)", (session_id, last_alert_at, last_alert_score, json.dumps(sorted(signal_ids))))
                        if deliver_alert:
                            db.execute("INSERT OR IGNORE INTO guardian_outbox VALUES (?, ?, ?)", (event_id, json.dumps(envelope), time.time() + 86400))
                if not inserted:
                    continue
                if deliver_alert:
                    await broadcast("guardian", envelope)
                await broadcast("elderly", event)
            elif role == "elderly" and event_type in {"transcript", "audio_chunk"}:
                await broadcast("ai", event)
            elif role == "guardian" and event_type == "guardian_command":
                action = event["action"]
                result = {"schema_version": "1.0", "event_type": "guardian_command_result", "command_id": event["command_id"], "session_id": event["session_id"], "action": action}
                if action == "REQUEST_STATUS":
                    result.update(outcome="status", session_active=event["session_id"] in active_sessions, device_connected=device_connected())
                else:
                    forwarded = await broadcast("elderly", event)
                    result["outcome"] = "acknowledged" if action == "ACKNOWLEDGE_ALERT" else ("forwarded" if forwarded else "device_unavailable")
                validators["guardian_command_result"].validate(result)
                await ws.send_json(result)
            else:
                await ws.send_json({"event_type": "error", "detail": "Event not allowed for this role"})
    except WebSocketDisconnect:
        pass
    finally:
        clients[role].discard(ws)


@app.websocket("/ws/elderly")
async def elderly_ws(ws: WebSocket) -> None:
    await event_socket(ws, "elderly")


@app.websocket("/ws/guardian")
async def guardian_ws(ws: WebSocket) -> None:
    await event_socket(ws, "guardian")


@app.websocket("/ws/ai")
async def ai_ws(ws: WebSocket) -> None:
    await event_socket(ws, "ai")

