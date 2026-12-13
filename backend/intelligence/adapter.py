"""Adapter entry point for ``backend.bridge.ai_worker --adapter``.

Consumes transcript events, returns a shared-contract ``risk_update`` event,
and clears in-memory intelligence state when the bridge ends a session.
Audio chunks are ignored; speech recognition belongs to Member 1.
"""

from .risk_engine import RiskEngine

_ENGINE = RiskEngine()


def process_event(event: dict) -> dict | None:
    event_type = event.get("event_type")
    session_id = event.get("session_id")
    if not isinstance(session_id, str) or not session_id:
        return None
    if event_type == "session_ended":
        _ENGINE.clear_session(session_id)
        return None
    if event_type == "transcript":
        return _ENGINE.update_context(session_id, event)
    # PCM/audio analysis is intentionally left to the speech module.
    return None
