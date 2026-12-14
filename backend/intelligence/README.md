# Scam intelligence and security (Member 2)

Local-first intelligence that consumes finalized `transcript` events and returns redacted `risk_update` objects. Detection combines explainable multilingual phrase rules with a project-trained offline Naive Bayes text classifier. The classifier can contribute a low-weight English signal when it finds scam-like language outside the rules; it cannot independently trigger a guardian alert. Scores are prototype heuristics, not fraud probabilities.

## Run

From repository root:

```powershell
python -m unittest discover -s tests/intelligence -v
python backend/intelligence/prepare_dataset.py
python backend/intelligence/train_nlp_model.py
python backend/intelligence/evaluate_classifier.py
```

Member 1's speech adapter invokes this module through `GS_INTELLIGENCE_ADAPTER=backend.intelligence.adapter:handle`. To run the intelligence hook directly against the bridge instead:

```powershell
python -m backend.bridge.ai_worker --adapter backend.intelligence.adapter:handle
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

PII redaction happens before dashboard evidence is created. Raw audio is never accepted by this module. Guardian payloads can be encrypted with AES-GCM via `encrypt_alert(payload, guardian_key)`; use the provisioned 32-byte guardian key, never a hard-coded key.

`ContextEngine` performs asynchronous review locally with the project-trained classifier and phrase rules. It validates signal IDs and evidence references, and can discount only ambiguous non-critical matches with supporting benign context. It has no API client, credentials, provider option, or network call. Transcript content remains on the device running the backend.

The bridge adapter runs this local review after transcript updates. A false-positive override can discount only ambiguous, cited, non-critical rules. The event explanation retains the local pre-review score, model confidence, and redacted reason; critical evidence remains in the active incident.

## Member 3 integration note

The module emits the shared v1 `risk_update` shape and uses the repository's optional `alert_priority: URGENT` field for a newly issued critical alert containing OTP/PIN solicitation. This matches the bridge cooldown bypass in `contracts/risk_event.schema.json`. Stable signal IDs are the uppercase identifiers listed by `signals.SIGNALS`; do not rename them downstream.

## Limitations

The project NLP model is a small multinomial Naive Bayes classifier trained exclusively from the supplied English corpus. It is a text classifier, not a general LLM. Its score is a ranking signal, not a calibrated fraud probability. Tamil and Hindi patterns use starter rules only and do not use the English model. The held-out corpus metrics are not production fraud accuracy.
