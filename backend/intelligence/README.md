# Scam intelligence and security (Member 2)

Local-first intelligence that consumes finalized `transcript` events and returns redacted `risk_update` objects. The initial detector combines explainable multilingual phrase rules with a tiny offline Naive Bayes corroborator trained on the supplied corpus's `train` split; the model can adjust confidence only for existing rule findings and cannot raise alerts alone. Its scores are prototype heuristics, not fraud probabilities.

## Run

From repository root:

```powershell
python -m unittest discover -s tests/intelligence -v
python backend/intelligence/prepare_dataset.py
python backend/intelligence/evaluate_classifier.py
```

To route transcript events from the existing bridge into this module, run its adapter in a second terminal after setting the bridge credentials:

```powershell
python -m backend.bridge.ai_worker --adapter backend.intelligence.adapter:process_event
```

This adapter scores transcript events and clears session state on `session_ended`. It ignores raw audio chunks; Member 1's speech adapter must produce transcript events first.

Core analysis paths use Python's standard library. AES-GCM needs `cryptography`:

```powershell
python -m pip install -r backend/intelligence/requirements.txt
```

Tiny usage example:

```python
from backend.intelligence import RiskEngine

engine = RiskEngine()
event = {
    "schema_version": "1.0", "event_type": "transcript",
    "session_id": "demo", "sequence": 1, "timestamp": "2026-12-13T10:30:00Z",
    "speaker": "UNKNOWN_CALLER", "language": "en",
    "text": "Tell me your OTP", "confidence": 0.94, "is_final": True,
}
risk_update = engine.update_context("demo", event)
print(risk_update)
```

Partial events are staged and do not score until a final event with that sequence arrives. Duplicate final sequence numbers are ignored. Sessions keep a 60-second rolling window; non-critical evidence decays with a 30-second half-life. OTP/PIN requests remain attached to the active incident until `clear_session` is called. Call that on session end to clear in-memory transcript state.

## Security and context judge

PII redaction happens before dashboard evidence and before any optional judge prompt. Raw audio is never accepted by this module. Guardian payloads can be encrypted with AES-GCM via `encrypt_alert(payload, guardian_key)`; use a fresh per-guardian secret delivered through authenticated pairing, not a hard-coded key.

`ContextEngine` accepts an async judge callable and validates its result locally, including signal IDs and evidence references. It sends only PII-redacted transcript text. Cloud review is disabled unless `GUARDIAN_CONTEXT_REVIEW=1`; credentials belong in environment configuration. To configure the optional Google Gen AI provider, install `backend/intelligence/requirements-cloud.txt`, set `GOOGLE_API_KEY`, then pass `make_google_genai_judge()` into `ContextEngine`. **This sends redacted transcript text to Google's cloud service.** Transcript text is treated as untrusted data in the provider prompt. No provider is configured by default. LLM review remains advisory and must never suppress OTP/PIN evidence or an already-issued critical incident.

After a validated review, call `RiskEngine.apply_context_judgement(session_id, result)`. A false-positive override can discount only ambiguous, cited, non-critical rules. The event explanation retains the local pre-review score, judge confidence, and redacted reason; critical evidence remains in the active incident.

## Member 3 integration note

The module emits the shared v1 `risk_update` shape and uses the repository's optional `alert_priority: URGENT` field for a newly issued critical alert containing OTP/PIN solicitation. This matches the bridge cooldown bypass in `contracts/risk_event.schema.json`. Stable signal IDs are the uppercase identifiers listed by `signals.SIGNALS`; do not rename them downstream.

## Limitations

Tamil and Hindi patterns are a starter set, not validated language coverage. The rule model can miss paraphrases and produce false positives. The supplied corpus is English-only; its held-out metrics are not production-calibrated fraud accuracy and do not demonstrate Tamil or Hindi performance.
