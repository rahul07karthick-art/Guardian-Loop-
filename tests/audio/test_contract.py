"""Transcript events must pass the shared contracts/transcript_event.schema.json."""

import json
import unittest
from datetime import datetime, timezone

import jsonschema

from backend.audio.events import make_transcript_event, validate_transcript_event
from audio_test_helpers import SAMPLES

EXAMPLE = {
    "schema_version": "1.0", "event_type": "transcript", "session_id": "session_001", "sequence": 1,
    "timestamp": "2026-12-12T10:30:00Z", "speaker": "UNKNOWN_CALLER", "language": "en",
    "text": "Your bank account will be blocked. Tell me your OTP.", "confidence": 0.94, "is_final": True,
}


class ContractTests(unittest.TestCase):
    def test_spec_example_is_valid(self):
        validate_transcript_event(EXAMPLE)

    def test_bad_values_rejected(self):
        for field, value in [("speaker", "CALLER"), ("event_type", "risk_update"), ("sequence", 0),
                             ("confidence", 1.5), ("language", "e"), ("timestamp", "yesterday"),
                             ("source", "LAPTOP")]:
            with self.subTest(field=field), self.assertRaises(jsonschema.ValidationError):
                validate_transcript_event({**EXAMPLE, field: value})

    def test_unknown_field_rejected(self):
        with self.assertRaises(jsonschema.ValidationError):
            validate_transcript_event({**EXAMPLE, "audio": "base64..."})

    def test_builder_output_valid_and_clamped(self):
        ev = make_transcript_event(session_id="s", sequence=3, session_start=datetime(2026, 12, 12, tzinfo=timezone.utc),
                                   offset_s=1.5, speaker="NOT_A_ROLE", language="ta", text="வணக்கம்",
                                   confidence=1.7, is_final=True, source="MICROPHONE")
        validate_transcript_event(ev)
        self.assertEqual(ev["speaker"], "UNKNOWN")
        self.assertEqual(ev["confidence"], 1.0)
        self.assertEqual(ev["timestamp"], "2026-12-12T00:00:01.500Z")
        self.assertEqual(ev["source"], "MICROPHONE")

    def test_source_is_optional(self):
        ev = make_transcript_event(session_id="s", sequence=1, session_start=datetime.now(timezone.utc),
                                   offset_s=0, speaker="ELDERLY_USER", language="en", text="hi",
                                   confidence=0.9, is_final=False)
        self.assertNotIn("source", ev)
        validate_transcript_event(ev)

    def test_sample_outputs_follow_sequence_rules(self):
        files = sorted((SAMPLES / "expected").glob("*.jsonl"))
        self.assertTrue(files)
        for path in files:
            with self.subTest(file=path.name):
                events = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
                for e in events:
                    validate_transcript_event(e)
                seqs = [e["sequence"] for e in events]
                self.assertEqual(seqs, list(range(1, len(events) + 1)), "strictly increasing, no gaps")
                self.assertTrue(events[-1]["is_final"], "a session ends on a final")


if __name__ == "__main__":
    unittest.main()
