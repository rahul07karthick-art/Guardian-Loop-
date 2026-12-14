"""Time-aware rolling-window analysis and stable risk-event generation."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import json
import math
import secrets
import threading
import time
from typing import Any

from .explanation_engine import generate_explanation, recommended_action
from .pii_redactor import redact_pii
from .signals import SIGNALS, classify_signals
from .classifier import default_classifier

WINDOW_SECONDS = 60
RECENCY_HALF_LIFE_SECONDS = 30
CRITICAL_IDS = {"OTP_SOLICITATION", "PIN_SOLICITATION"}


@dataclass
class _Session:
    turns: list[dict[str, Any]] = field(default_factory=list)
    seen_sequences: set[tuple[str, int]] = field(default_factory=set)
    partials: dict[tuple[str, int], dict] = field(default_factory=dict)
    critical_history: dict[str, dict] = field(default_factory=dict)
    alerted_fingerprints: set[str] = field(default_factory=set)
    critical_alerted: bool = False
    alerted_critical_signals: set[str] = field(default_factory=set)
    context_note: str | None = None
    last_language: str = "en"
    last_event: dict | None = None
    lock: threading.RLock = field(default_factory=threading.RLock)


class RiskEngine:
    def __init__(self, clock=time.time):
        self._sessions: dict[str, _Session] = {}
        self._clock = clock
        self._guard = threading.RLock()

    def _state(self, session_id: str) -> _Session:
        with self._guard:
            return self._sessions.setdefault(session_id, _Session())

    def update_context(self, session_id: str, transcript: dict | str) -> dict | None:
        """Accept a transcript contract event. Partial events are staged, never scored."""
        event = json.loads(transcript) if isinstance(transcript, str) else dict(transcript)
        if event.get("event_type", "transcript") != "transcript":
            raise ValueError("expected transcript event")
        if event.get("session_id", session_id) != session_id:
            raise ValueError("session_id does not match transcript event")
        if not isinstance(event.get("text"), str) or not event["text"].strip():
            return None
        if not isinstance(event.get("sequence"), int) or event["sequence"] < 0:
            raise ValueError("transcript sequence must be a non-negative integer")
        speaker = event.get("speaker", "UNKNOWN")
        if speaker not in {"UNKNOWN_CALLER", "ELDERLY_USER", "GUARDIAN", "UNKNOWN"}:
            raise ValueError("unsupported transcript speaker")
        state = self._state(session_id)
        with state.lock:
            key = (session_id, event["sequence"])
            if key in state.seen_sequences:
                return state.last_event
            if not event.get("is_final", True):
                state.partials[key] = event
                return None
            # Speech adapters may give every partial its own sequence number;
            # the next final replaces all partials since the previous final.
            state.partials.clear()
            state.seen_sequences.add(key)
            now = self._timestamp(event.get("timestamp"))
            language = str(event.get("language", "en"))
            findings = classify_signals(event["text"], language)
            model_score = default_classifier().predict_scam_score(event["text"])
            if findings and model_score >= 0.75:
                for finding in findings:
                    finding["confidence"] = round(max(float(finding["confidence"]), model_score * 0.9), 2)
            elif not findings and language.lower().split("-")[0] == "en" and model_score >= 0.90:
                # A strong local model result can cover paraphrases outside explicit rules.
                # It is a moderate-weight signal and cannot independently trigger a guardian alert.
                findings.append({
                    "signal": "MODEL_SCAM_CLASSIFICATION",
                    "label": SIGNALS["MODEL_SCAM_CLASSIFICATION"].label,
                    "weight": SIGNALS["MODEL_SCAM_CLASSIFICATION"].weight,
                    "severity": SIGNALS["MODEL_SCAM_CLASSIFICATION"].severity,
                    "confidence": 0.80,
                    "evidence_text": redact_pii(event["text"], language)[:180],
                })
            turn = {
                "sequence": event["sequence"], "timestamp": now, "speaker": speaker,
                "language": language, "text": event["text"], "redacted_text": redact_pii(event["text"], language),
                "is_final": True, "findings": findings,
                "segment_ref": f"{session_id}:{event['sequence']}",
            }
            state.turns.append(turn)
            state.last_language = language
            for finding in findings:
                if finding["signal"] in CRITICAL_IDS:
                    state.critical_history[finding["signal"]] = {**finding, "turn": turn}
            state.turns = [t for t in state.turns if now - t["timestamp"] <= WINDOW_SECONDS]
            result = self.calculate_risk(session_id, now=now)
            state.last_event = result
            return result

    def apply_context_judgement(self, session_id: str, result: Any) -> dict:
        """Apply only an evidence-backed advisory reduction to ambiguous rules.

        Critical OTP/PIN evidence is immutable here. Any prior critical incident
        remains in critical_history and continues to force a CRITICAL score.
        """
        state = self._state(session_id)
        with state.lock:
            confidence = float(result.confidence)
            refs = set(result.evidence_segment_refs)
            accepted = {str(item["signal"]) for item in result.signals}
            ambiguous = {"ARTIFICIAL_URGENCY", "ACCOUNT_SUSPENSION_THREAT",
                         "UNUSUAL_PAYMENT_REQUEST", "PERSONAL_DATA_EXTRACTION"}
            removed: list[str] = []
            before = self.calculate_risk(session_id, record_alert=False)["risk_score"]
            if result.false_positive_override:
                for turn in state.turns:
                    if turn["segment_ref"] not in refs:
                        continue
                    retained = []
                    for finding in turn["findings"]:
                        sid = str(finding["signal"])
                        if sid in ambiguous and sid not in accepted:
                            removed.append(sid)
                        else:
                            retained.append(finding)
                    turn["findings"] = retained
            if result.false_positive_override and removed:
                detail = result.override_reason or "Ambiguous non-critical keyword evidence was discounted by contextual review."
                state.context_note = (f"Context review confidence {confidence:.2f}; local pre-review score {before}. "
                                      f"{redact_pii(detail)}")
            updated = self.calculate_risk(session_id)
            if state.context_note:
                updated["explanations"] = [*updated["explanations"], state.context_note]
            state.last_event = updated
            return updated

    def calculate_risk(self, session_id: str, now: float | None = None, record_alert: bool = True) -> dict:
        state = self._state(session_id)
        with state.lock:
            current = self._clock() if now is None else now
            state.turns = [t for t in state.turns if current - t["timestamp"] <= WINDOW_SECONDS]
            by_signal: dict[str, dict] = {}
            for turn in state.turns:
                age = max(0.0, current - turn["timestamp"])
                decay = math.pow(0.5, age / RECENCY_HALF_LIFE_SECONDS)
                for f in turn["findings"]:
                    sid = str(f["signal"])
                    weighted = int(f["weight"]) * float(f["confidence"]) * decay
                    prior = by_signal.get(sid)
                    if prior is None or weighted > prior["weighted"]:
                        by_signal[sid] = {**f, "weighted": weighted, "turn": turn}
            # Consecutive corroborating turns add evidence, capped at twice base weight.
            counts: dict[str, int] = {}
            for turn in state.turns:
                for f in turn["findings"]:
                    counts[str(f["signal"])] = counts.get(str(f["signal"]), 0) + 1
            for sid, item in by_signal.items():
                item["weighted"] *= min(2.0, 1.0 + 0.25 * max(0, counts[sid] - 1))
            # Critical evidence remains active for this incident even after it leaves the window.
            for sid, historical in state.critical_history.items():
                if sid not in by_signal:
                    by_signal[sid] = {**historical, "weighted": float(SIGNALS[sid].weight), "turn": historical["turn"], "persistent": True}
            triggered = [
                {"signal": sid, "weight": SIGNALS[sid].weight,
                 "confidence": round(float(data["confidence"]), 2)}
                for sid, data in by_signal.items()
            ]
            score = min(100, round(sum(float(d["weighted"]) for d in by_signal.values())))
            explicit_critical = bool(CRITICAL_IDS & by_signal.keys())
            # OTP/PIN requests bypass caregiver throttles immediately even before score accumulation.
            if explicit_critical:
                score = max(score, 70)
            level = "CRITICAL" if score >= 70 else "HIGH" if score >= 50 else "MODERATE" if score >= 25 else "LOW"
            signature = ",".join(sorted(by_signal))
            critical = level == "CRITICAL"
            new_critical_signals = (CRITICAL_IDS & by_signal.keys()) - state.alerted_critical_signals
            should_alert = critical and (not state.critical_alerted or bool(new_critical_signals))
            alert_triggered = should_alert and record_alert
            if alert_triggered:
                state.critical_alerted = True
                state.alerted_critical_signals.update(new_critical_signals)
            fingerprint = hashlib.sha256(f"{session_id}|{signature}".encode()).hexdigest()[:16]
            state.alerted_fingerprints.add(fingerprint)
            evidence_turn = max(state.turns, key=lambda t: t["timestamp"]) if state.turns else None
            if explicit_critical:
                evidence_turn = by_signal[next(iter(CRITICAL_IDS & by_signal.keys()))]["turn"]
            redacted_evidence = None
            if evidence_turn:
                redacted_evidence = {"speaker": evidence_turn["speaker"], "language": evidence_turn["language"],
                                     "redacted_text": evidence_turn["redacted_text"], "is_final": True}
            else:
                redacted_evidence = {"speaker": "UNKNOWN", "language": state.last_language,
                                     "redacted_text": "", "is_final": True}
            timestamp = datetime.fromtimestamp(current, timezone.utc).isoformat().replace("+00:00", "Z")
            result = {
                "schema_version": "1.0", "event_type": "risk_update", "session_id": session_id,
                "event_id": f"risk_{secrets.token_hex(16)}", "timestamp": timestamp, "risk_score": score,
                "risk_level": level, "alert_triggered": alert_triggered,
                # Existing shared contract field consumed by Member 3's cooldown bypass.
                "alert_priority": "URGENT" if alert_triggered and bool(new_critical_signals) else "NORMAL",
                "language": evidence_turn["language"] if evidence_turn else state.last_language,
                "privacy_mode": "redacted", "triggered_signals": triggered,
                "explanations": generate_explanation(triggered), "latest_turn": redacted_evidence,
                "recommended_action": recommended_action(triggered),
            }
            return result

    def clear_session(self, session_id: str) -> None:
        with self._guard:
            self._sessions.pop(session_id, None)

    def context_window(self, session_id: str) -> list[dict]:
        """Return an in-process snapshot for the local context judge."""
        state = self._state(session_id)
        with state.lock:
            return [{"text": turn["text"], "language": turn["language"],
                     "segment_ref": turn["segment_ref"], "findings": [dict(f) for f in turn["findings"]]}
                    for turn in state.turns]

    @staticmethod
    def _timestamp(value: Any) -> float:
        if value is None:
            return time.time()
        try:
            return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
        except (ValueError, TypeError):
            raise ValueError("transcript timestamp must be ISO-8601")


_default_engine = RiskEngine()


def update_context(session_id: str, transcript: dict | str) -> dict | None:
    return _default_engine.update_context(session_id, transcript)


def calculate_risk(session_id: str) -> dict:
    return _default_engine.calculate_risk(session_id)


def clear_session(session_id: str) -> None:
    _default_engine.clear_session(session_id)
