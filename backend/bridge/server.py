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
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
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
    }.items()
}
# This first bridge supports one explicitly provisioned elderly/guardian pair.
started_at = datetime.now(timezone.utc)



class PairRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pairing_code: str = Field(min_length=8, max_length=128)
    device_id: str = Field(min_length=1, max_length=128)


class SessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: str = Field(min_length=1, max_length=128)


@contextmanager
def connect_db():
    db = sqlite3.connect(DB_PATH)
    db.execute("CREATE TABLE IF NOT EXISTS sessions (session_id TEXT PRIMARY KEY, state TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS guardian_outbox (event_id TEXT PRIMARY KEY, envelope TEXT NOT NULL, expires_at REAL NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS websocket_tickets (token_hash TEXT PRIMARY KEY, expires_at REAL NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS enrollment (code_hash TEXT PRIMARY KEY, expires_at REAL NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS incidents (event_id TEXT PRIMARY KEY, session_id TEXT NOT NULL, created_at TEXT NOT NULL, risk_level TEXT NOT NULL, payload TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS device_credentials (device_id TEXT PRIMARY KEY, token_hash TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS processed_messages (message_id TEXT PRIMARY KEY)")
    db.execute("CREATE TABLE IF NOT EXISTS pairing_state (id INTEGER PRIMARY KEY CHECK (id = 1), used INTEGER NOT NULL)")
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
        if code:
            db.execute("INSERT OR IGNORE INTO enrollment VALUES (?, ?)", (hashlib.sha256(code.encode()).hexdigest(), time.time() + 300))
        # Existing plaintext prototype incidents are sanitized and encrypted before serving.
        for event_id, raw in db.execute("SELECT event_id, payload FROM incidents").fetchall():
            event = json.loads(raw)
            if event.get("event_type") == "risk_update":
                db.execute("UPDATE incidents SET payload = ? WHERE event_id = ?", (json.dumps(encrypt_alert(redact_evidence(event))), event_id))
    yield


app = FastAPI(title="Guardian Shield AI Bridge", version="0.1.0", lifespan=lifespan)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "mode": "local"}


@app.post("/api/v1/pair")
async def pair(request: PairRequest) -> dict[str, str]:
    expected = os.getenv("PAIRING_CODE")
    if not constant_time_match(request.pairing_code, expected):
        raise HTTPException(status_code=403, detail="Pairing code is invalid, expired, or already used")
    token = secrets.token_urlsafe(32)
    with connect_db() as db:
        code_hash = hashlib.sha256(request.pairing_code.encode()).hexdigest()
        db.execute("INSERT OR IGNORE INTO enrollment VALUES (?, ?)", (code_hash, started_at.timestamp() + 300))
        expiry = db.execute("SELECT expires_at FROM enrollment WHERE code_hash = ?", (code_hash,)).fetchone()[0]
        if expiry <= time.time():
            raise HTTPException(status_code=403, detail="Pairing code expired")
        db.execute("INSERT OR IGNORE INTO pairing_state (id, used) VALUES (1, 0)")
        changed = db.execute("UPDATE pairing_state SET used = 1 WHERE id = 1 AND used = 0").rowcount
        if not changed:
            raise HTTPException(status_code=403, detail="Pairing code is invalid, expired, or already used")
        db.execute("DELETE FROM device_credentials")
        db.execute("INSERT INTO device_credentials VALUES (?, ?)", (request.device_id, hashlib.sha256(token.encode()).hexdigest()))
    return {"status": "paired", "device_id": request.device_id, "device_token": token}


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
    await broadcast("ai", {"event_type": "session_ended", "session_id": request.session_id})
    return {"session_id": request.session_id, "status": "ended"}


@app.get("/api/v1/session/status")
async def session_status(_: str = Depends(role_dependency("elderly"))) -> dict[str, Any]:
    return {"sessions": active_sessions, "ai_connected": bool(clients["ai"]), "guardian_connected": bool(clients["guardian"])}


@app.get("/api/v1/incidents")
async def incidents(_: str = Depends(role_dependency("guardian"))) -> list[dict[str, Any]]:
    with connect_db() as db:
        rows = db.execute("SELECT payload FROM incidents ORDER BY created_at DESC LIMIT 100").fetchall()
    return [json.loads(row[0]) for row in rows]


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


async def broadcast(role: str, payload: dict[str, Any]) -> None:
    stale = []
    for ws in tuple(clients[role]):
        try:
            await asyncio.wait_for(ws.send_json(payload), timeout=2)
        except Exception:
            stale.append(ws)
    for ws in stale:
        clients[role].discard(ws)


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
            if not isinstance(event, dict) or event.get("schema_version") != "1.0":
                await ws.send_json({"event_type": "error", "detail": "Invalid event envelope"})
                continue
            event_type = event.get("event_type")
            allowed = {"ai": {"risk_update"}, "elderly": {"transcript", "audio_chunk"}, "guardian": {"guardian_command"}}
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
                    if event["sequence"] <= session.get("sequence", 0):
                        raise ValueError("Duplicate or out-of-order transcript")
                    session["sequence"] = event["sequence"]
                    save_session(event["session_id"])
                if event_type == "guardian_command":
                    with connect_db() as db:
                        inserted = db.execute("INSERT OR IGNORE INTO processed_messages VALUES (?)", (event["command_id"],)).rowcount
                    if not inserted:
                        raise ValueError("Duplicate command")
            except (ValidationError, ValueError):
                # Never reflect input values: validation errors may contain sensitive text.
                await ws.send_json({"event_type": "error", "detail": "Invalid, expired, duplicate, or unauthorized event"})
                continue
            if role == "ai" and event_type == "risk_update":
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
                with connect_db() as db:
                    inserted = db.execute("INSERT OR IGNORE INTO incidents VALUES (?, ?, ?, ?, ?)", (event_id, session_id, event.get("timestamp", datetime.now(timezone.utc).isoformat()), str(event.get("risk_level", "UNKNOWN")), json.dumps(envelope))).rowcount
                if not inserted:
                    continue
                if event["alert_triggered"] and event["risk_score"] >= 70:
                    with connect_db() as db:
                        db.execute("INSERT OR IGNORE INTO guardian_outbox VALUES (?, ?, ?)", (event_id, json.dumps(envelope), time.time() + 86400))
                    await broadcast("guardian", envelope)
                await broadcast("elderly", event)
            elif role == "elderly" and event_type in {"transcript", "audio_chunk"}:
                await broadcast("ai", event)
            elif role == "guardian" and event_type == "guardian_command":
                if event.get("action") not in {"ACKNOWLEDGE_ALERT", "PLAY_WARNING", "CONTACT_ELDERLY", "SEND_SAFETY_GUIDANCE", "REQUEST_STATUS"}:
                    await ws.send_json({"event_type": "error", "detail": "Unsupported guardian command"})
                    continue
                if event["action"] == "ACKNOWLEDGE_ALERT":
                    with connect_db() as db:
                        db.execute("DELETE FROM guardian_outbox WHERE event_id IN (SELECT event_id FROM incidents WHERE session_id = ?)", (event["session_id"],))
                await broadcast("elderly", event)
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

