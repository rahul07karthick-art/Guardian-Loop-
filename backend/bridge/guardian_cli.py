"""Issue private phone QR grants and send fixed guardian commands."""

import argparse
import asyncio
import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from websockets.asyncio.client import connect

from .private_files import is_private_file
from .pairing_qr import payload, save_qr

ACTIONS = ("ACKNOWLEDGE_ALERT", "PLAY_WARNING", "CONTACT_ELDERLY", "SEND_SAFETY_GUIDANCE", "REQUEST_STATUS")
RESULT_FIELDS = ("event_type", "command_id", "session_id", "action", "outcome", "session_active", "device_connected")


def load_guardian_env(path: str | Path) -> dict[str, str]:
    path = Path(path)
    if not is_private_file(path):
        raise PermissionError("guardian.env must be readable only by its owner")
    values = {}
    for line in path.read_text().splitlines():
        if not line or line.lstrip().startswith("#"):
            continue
        key, separator, value = line.partition("=")
        if separator and key in {"GUARDIAN_TOKEN", "GUARDIAN_ID"}:
            values[key] = value
    if not values.get("GUARDIAN_TOKEN"):
        raise ValueError("guardian.env must contain GUARDIAN_TOKEN")
    values.setdefault("GUARDIAN_ID", "guardian_001")
    return values


def bridge_origin(value: str) -> str:
    parsed = urlsplit(value.strip().rstrip("/"))
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment:
        raise ValueError("Use a bridge origin without path, credentials, query, or fragment")
    if parsed.scheme == "http" and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise ValueError("Use HTTPS for a bridge outside this computer")
    return urlunsplit((parsed.scheme, parsed.netloc, "", "", ""))


def make_command(action: str, session_id: str, guardian_id: str, command_id: str) -> dict[str, str]:
    if action not in ACTIONS or not session_id or len(session_id) > 128 or not command_id:
        raise ValueError("Invalid command")
    return dict(schema_version="1.0", event_type="guardian_command", command_id=command_id, session_id=session_id,
                action=action, issued_by=guardian_id, timestamp=datetime.now(timezone.utc).isoformat())


def safe_result(result: dict) -> dict:
    return {key: result[key] for key in RESULT_FIELDS if key in result}


def choose_session_id(response: dict) -> str:
    sessions = response.get("sessions", [])
    if not isinstance(sessions, list) or len(sessions) != 1 or not isinstance(sessions[0], dict) or not isinstance(sessions[0].get("session_id"), str) or not sessions[0]["session_id"]:
        raise ValueError("Expected exactly one active session")
    return sessions[0]["session_id"]


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def api_request(origin: str, path: str, token: str, method: str = "POST") -> dict:
    data = b"{}" if method == "POST" else None
    request = Request(origin + path, data=data, headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"}, method=method)
    try:
        with build_opener(_NoRedirect).open(request, timeout=10) as response:
            return json.loads(response.read())
    except HTTPError as error:
        raise RuntimeError(f"Bridge request failed (HTTP {error.code})") from None
    except URLError:
        raise RuntimeError("Could not reach the bridge") from None


def issue_qr(origin: str, token: str, endpoint: str, kind: str, output: str | Path) -> None:
    origin = bridge_origin(origin)
    grant = api_request(origin, endpoint, token)
    code_key = "pairing_code" if kind == "guardian_pairing" else "unlock_code"
    code = grant.get(code_key)
    if not isinstance(code, str):
        raise RuntimeError("Bridge returned an invalid one-time grant")
    save_qr(payload(origin, code, kind), output)


async def send_command(origin: str, token: str, guardian_id: str, action: str, session_id: str | None, command_id: str) -> dict:
    origin = bridge_origin(origin)
    if not session_id:
        session_id = choose_session_id(api_request(origin, "/api/v1/guardian/sessions", token, "GET"))
    parsed = urlsplit(origin)
    parsed = parsed._replace(scheme="wss" if parsed.scheme == "https" else "ws", path="/ws/guardian")
    uri = urlunsplit(parsed)
    command = make_command(action, session_id, guardian_id, command_id)
    try:
        async with connect(uri, additional_headers={"Authorization": "Bearer " + token}, proxy=None, open_timeout=10) as socket:
            ready = json.loads(await asyncio.wait_for(socket.recv(), timeout=10))
            if ready.get("event_type") != "guardian_ready":
                raise RuntimeError("Bridge did not accept the guardian connection")
            await socket.send(json.dumps(command))
            while True:
                result = json.loads(await asyncio.wait_for(socket.recv(), timeout=15))
                if result.get("event_type") == "error":
                    raise RuntimeError("Bridge rejected the command")
                if result.get("event_type") == "guardian_command_result" and result.get("command_id") == command_id:
                    return safe_result(result)
    except asyncio.TimeoutError:
        raise RuntimeError("No correlated result arrived from the bridge") from None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="operation", required=True)
    for name, endpoint, kind, default in (
        ("enrollment", "/api/v1/guardian/enrollment", "guardian_pairing", "pairing-qr.svg"),
        ("settings-unlock", "/api/v1/guardian/settings-unlock", "guardian_settings_unlock", "settings-unlock-qr.svg"),
    ):
        sub = commands.add_parser(name)
        sub.add_argument("--url", required=True)
        sub.add_argument("--output", default=default)
        sub.add_argument("--guardian-env", default="guardian.env")
        sub.set_defaults(endpoint=endpoint, kind=kind)
    command = commands.add_parser("command")
    command.add_argument("--url", required=True)
    command.add_argument("--action", required=True, choices=ACTIONS)
    command.add_argument("--session-id", help="Optional when the bridge has one active session")
    command.add_argument("--guardian-env", default="guardian.env")
    args = parser.parse_args()
    try:
        config = load_guardian_env(args.guardian_env)
        if args.operation == "command":
            result = asyncio.run(send_command(args.url, config["GUARDIAN_TOKEN"], config["GUARDIAN_ID"], args.action, args.session_id, str(uuid.uuid4())))
            print(json.dumps(result, sort_keys=True))
        else:
            issue_qr(args.url, config["GUARDIAN_TOKEN"], args.endpoint, args.kind, args.output)
            print(f"Private one-time QR saved to {args.output}. Show it only to the phone owner and delete it after use.")
    except (OSError, PermissionError, ValueError, RuntimeError) as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    main()
