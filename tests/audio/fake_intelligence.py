"""Stand-in for Member 2's adapter, used only by the bridge integration test.

It is NOT scam detection: it returns a clearly labelled TEST risk event when a
final caller transcript mentions OTP, to prove that the speech adapter hands
final transcripts on and that the returned risk event reaches the bridge.
"""

import secrets
from datetime import datetime, timezone

seen_finals: list[dict] = []


def handle(event):
    if event.get("event_type") != "transcript" or not event.get("is_final"):
        return None
    seen_finals.append(event)
    if "otp" not in event["text"].lower():
        return None
    return dict(
        schema_version="1.0", event_type="risk_update", session_id=event["session_id"],
        event_id=secrets.token_hex(16), timestamp=datetime.now(timezone.utc).isoformat(),
        risk_score=75, risk_level="CRITICAL", alert_triggered=True, language=event["language"],
        privacy_mode="redacted",
        triggered_signals=[dict(signal="OTP_SOLICITATION", weight=15, confidence=1.0)],
        explanations=["TEST FIXTURE: final transcript mentioned OTP."],
        latest_turn=dict(speaker=event["speaker"], language=event["language"],
                         redacted_text="TEST FIXTURE", is_final=True),
        recommended_action="TEST FIXTURE: not real scam detection.",
    )
