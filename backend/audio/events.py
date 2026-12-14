"""Build and validate transcript events against the shared contracts/transcript_event.schema.json."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from functools import lru_cache

from .settings import REPO_ROOT, SPEAKER_VALUES

SCHEMA_PATH = REPO_ROOT / "contracts" / "transcript_event.schema.json"


def iso_utc(dt: datetime) -> str:
    dt = dt.astimezone(timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{dt.microsecond // 1000:03d}Z"


def make_transcript_event(*, session_id: str, sequence: int, session_start: datetime, offset_s: float,
                          speaker: str, language: str, text: str, confidence: float,
                          is_final: bool, source: str | None = None) -> dict:
    if speaker not in SPEAKER_VALUES:
        speaker = "UNKNOWN"
    event = {
        "schema_version": "1.0",
        "event_type": "transcript",
        "session_id": session_id,
        "sequence": int(sequence),
        "timestamp": iso_utc(session_start + timedelta(seconds=offset_s)),
        "speaker": speaker,
        "language": language if language and len(language) >= 2 else "unknown",
        "text": text,
        "confidence": round(float(min(max(confidence, 0.0), 1.0)), 2),
        "is_final": bool(is_final),
    }
    if source:
        event["source"] = source  # optional field in the shared schema: MICROPHONE | SAMSUNG_CAPTIONS
    return event


@lru_cache(maxsize=1)
def _validator():
    import jsonschema
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    return jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker())


def validate_transcript_event(event: dict) -> None:
    """Raise jsonschema.ValidationError if the event breaks the contract."""
    _validator().validate(event)
