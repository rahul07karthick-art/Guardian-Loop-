"""Adapter entry point for ``backend.bridge.ai_worker --adapter``.

Consumes transcript events, returns a shared-contract ``risk_update`` event,
and clears in-memory intelligence state when the bridge ends a session.
Audio chunks are ignored; speech recognition belongs to Member 1.
"""

from .risk_engine import RiskEngine
from .context_engine import ContextEngine

_ENGINE = RiskEngine()
_CONTEXT = ContextEngine()


async def process_event(event: dict) -> dict | None:
    event_type = event.get("event_type")
    session_id = event.get("session_id")
    if not isinstance(session_id, str) or not session_id:
        return None
    if event_type == "session_ended":
        _ENGINE.clear_session(session_id)
        _CONTEXT.clear_session(session_id)
        return None
    if event_type == "transcript":
        risk = _ENGINE.update_context(session_id, event)
        if risk is None or risk["risk_level"] == "CRITICAL":
            return risk
        review = await _CONTEXT.maybe_review(session_id, _ENGINE.context_window(session_id), risk["risk_score"])
        return _ENGINE.apply_context_judgement(session_id, review) if review else risk
    # PCM/audio analysis is intentionally left to the speech module.
    return None


# Member 1's audio adapter loads this hook by the agreed module:function path.
handle = process_event
