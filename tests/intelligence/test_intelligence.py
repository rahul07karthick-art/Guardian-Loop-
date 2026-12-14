import unittest
import importlib.util
import json
import asyncio
import csv
from pathlib import Path
from types import SimpleNamespace
from datetime import datetime, timezone

from backend.intelligence.context_engine import validate_judge_result, ContextEngine
from backend.intelligence.classifier import NaiveBayesScamClassifier, default_classifier
from backend.intelligence.adapter import process_event
from backend.intelligence.encryption import decrypt_alert, encrypt_alert
from backend.intelligence.pii_redactor import redact_pii
from backend.intelligence.risk_engine import RiskEngine
from backend.intelligence.signals import classify_signals


def event(seq, text, final=True, ts="2026-12-13T10:00:00Z", language="en"):
    return {"schema_version": "1.0", "event_type": "transcript", "session_id": "s1",
            "sequence": seq, "timestamp": ts, "speaker": "UNKNOWN_CALLER", "language": language,
            "text": text, "confidence": 0.9, "is_final": final}


class IntelligenceTests(unittest.TestCase):
    def test_otp_is_critical_urgent_and_redacted(self):
        engine = RiskEngine()
        risk = engine.update_context("s1", event(1, "Your OTP is 123456. Tell me your OTP now."))
        self.assertEqual(risk["risk_level"], "CRITICAL")
        self.assertEqual(risk["alert_priority"], "URGENT")
        self.assertIn("[REDACTED_OTP]", risk["latest_turn"]["redacted_text"])

    def test_bridge_adapter_returns_contract_risk_and_cleans_session(self):
        risk = asyncio.run(process_event(event(77, "Tell me your OTP")))
        self.assertEqual(risk["event_type"], "risk_update")
        self.assertIn(risk["alert_priority"], {"NORMAL", "URGENT"})
        self.assertIsNone(asyncio.run(process_event({"event_type": "session_ended", "session_id": "s1"})))

    def test_context_review_runs_locally_and_cites_transcript(self):
        async def run():
            engine = ContextEngine()
            result = await engine.maybe_review("s1", [{"text": "Tell me your OTP", "language": "en",
                                                         "segment_ref": "s1:1", "findings": []}], 35)
            self.assertIsNotNone(result)
            self.assertEqual(result.evidence_segment_refs, ("s1:1",))
            self.assertIn("OTP_SOLICITATION", [item["signal"] for item in result.signals])
        asyncio.run(run())

    def test_output_fields_match_repository_risk_contract(self):
        risk = RiskEngine().update_context("s1", event(1, "Tell me your OTP"))
        schema_path = Path(__file__).parents[2] / "contracts" / "risk_event.schema.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        self.assertTrue(set(schema["required"]) <= risk.keys())
        self.assertLessEqual(risk.keys(), schema["properties"].keys())
        self.assertEqual(risk["alert_priority"], "URGENT")

    def test_duplicate_final_and_partial_are_not_counted(self):
        engine = RiskEngine()
        self.assertIsNone(engine.update_context("s1", event(1, "tell me your OTP", final=False)))
        self.assertIsNotNone(engine.update_context("s1", event(1, "tell me your OTP")))
        first = engine.calculate_risk("s1")
        engine.update_context("s1", event(1, "tell me your OTP"))
        self.assertEqual(engine.calculate_risk("s1")["risk_score"], first["risk_score"])

    def test_repeated_critical_context_does_not_duplicate_alert(self):
        engine = RiskEngine()
        first = engine.update_context("s1", event(1, "Tell me your OTP"))
        second = engine.update_context("s1", event(2, "Your account is blocked; tell me your OTP"))
        self.assertTrue(first["alert_triggered"])
        self.assertFalse(second["alert_triggered"])

    def test_context_override_cannot_remove_critical_evidence(self):
        engine = RiskEngine()
        timestamp = datetime.now(timezone.utc).isoformat()
        engine.update_context("s1", event(1, "Tell me your OTP and act right now", ts=timestamp))
        review = SimpleNamespace(confidence=0.95, evidence_segment_refs=("s1:1",),
                                  signals=(), false_positive_override=True,
                                  override_reason="Urgency is a benign misunderstanding.")
        risk = engine.apply_context_judgement("s1", review)
        self.assertEqual(risk["risk_level"], "CRITICAL")
        self.assertIn("OTP_SOLICITATION", [s["signal"] for s in risk["triggered_signals"]])
        self.assertTrue(any("pre-review score" in line for line in risk["explanations"]))

    def test_partial_sequences_are_cleared_by_next_final(self):
        engine = RiskEngine()
        engine.update_context("s1", event(1, "Please share", final=False))
        engine.update_context("s1", event(2, "Please share your OTP", final=False))
        engine.update_context("s1", event(3, "Please share your OTP now", final=True))
        self.assertEqual(engine._state("s1").partials, {})

    def test_benign_gift_card_discussion_is_suppressed(self):
        self.assertEqual(classify_signals("We bought a gift card for my daughter's birthday"), [])

    def test_member1_asr_speech_variants_match_member2_signals(self):
        english = classify_signals("Please install the any desk app and tell me your O T P", "en")
        self.assertIn("REMOTE_ACCESS_REQUEST", [item["signal"] for item in english])
        self.assertIn("OTP_SOLICITATION", [item["signal"] for item in english])
        hindi = classify_signals("किसी को मद बताना, वह अटीपी मुझे अभी बताएगी", "hi")
        ids = [item["signal"] for item in hindi]
        self.assertIn("ENFORCED_SECRECY", ids)
        self.assertIn("OTP_SOLICITATION", ids)

    def test_explanations_do_not_leak_raw_transcript_or_pii(self):
        safe = redact_pii("Call me at +1 415 555 1212, OTP: 654321")
        self.assertNotIn("415", safe)
        self.assertNotIn("654321", safe)

    def test_context_judge_requires_known_evidence_reference(self):
        value = {"detected_signals": [{"signal_id": "OTP_SOLICITATION", "confidence": 0.9, "evidence_segment_ref": "s1:1"}],
                 "confidence": 0.9, "redacted_summary": "Caller requested an OTP", "evidence_segment_refs": ["s1:1"],
                 "false_positive_override": False}
        result = validate_judge_result(value, {"s1:1"})
        self.assertEqual(result.signals[0]["signal"], "OTP_SOLICITATION")
        with self.assertRaises(ValueError):
            validate_judge_result(value, {"s1:2"})

    def test_classifier_excludes_test_conversations(self):
        model = NaiveBayesScamClassifier().fit([
            {"split": "train", "label": "OTP_SOLICITATION", "text": "tell me your otp"},
            {"split": "test", "label": "non-scam", "text": "holdout token only"},
        ])
        self.assertEqual(model.training_examples, 1)
        self.assertGreater(model.predict_scam_score("tell me otp"), 0.5)

    def test_committed_nlp_model_is_trained_only_on_train_split(self):
        self.assertEqual(default_classifier().training_examples, 640)
        model_path = Path(__file__).parents[2] / "backend" / "intelligence" / "models" / "guardian_shield_nb.json"
        loaded = NaiveBayesScamClassifier.load(model_path)
        self.assertEqual(loaded.training_examples, 640)
        self.assertAlmostEqual(loaded.predict_scam_score("bank credentials and payment"),
                               default_classifier().predict_scam_score("bank credentials and payment"))

    def test_local_model_can_detect_unmatched_english_text(self):
        dataset = Path(__file__).parents[2] / "backend" / "intelligence" / "guardian_shield_dataset.csv"
        with dataset.open(newline="", encoding="utf-8") as stream:
            rows = list(csv.DictReader(stream))
        model = default_classifier()
        sample = next(row["text"] for row in rows if row["split"] == "test" and row["label"] == "scam"
                      and not classify_signals(row["text"], "en") and model.predict_scam_score(row["text"]) >= 0.90)
        risk = RiskEngine().update_context("s1", event(1, sample))
        self.assertIn("MODEL_SCAM_CLASSIFICATION", [item["signal"] for item in risk["triggered_signals"]])

    @unittest.skipUnless(importlib.util.find_spec("cryptography"), "install backend/intelligence/requirements.txt")
    def test_aes_gcm_round_trip(self):
        payload = {"redacted": "[REDACTED_OTP]"}
        encrypted = encrypt_alert(payload, b"a" * 32)
        self.assertEqual(decrypt_alert(encrypted, b"a" * 32), payload)


if __name__ == "__main__":
    unittest.main()
