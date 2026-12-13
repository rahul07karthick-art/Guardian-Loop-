"""Asynchronous, fully local context review for transcript windows."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import json

from .classifier import NaiveBayesScamClassifier, default_classifier
from .pii_redactor import redact_pii
from .signals import SIGNALS, classify_signals


@dataclass(frozen=True)
class ContextJudgeResult:
    signals: tuple[dict, ...]
    confidence: float
    redacted_summary: str
    evidence_segment_refs: tuple[str, ...]
    false_positive_override: bool
    override_reason: str | None = None


def validate_judge_result(value: object, known_segment_refs: set[str]) -> ContextJudgeResult:
    """Validate the local review result at the same boundary as other module events."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError as exc:
            raise ValueError("Context result is invalid JSON") from exc
    if not isinstance(value, dict):
        raise ValueError("Context result must be an object")
    required = {"detected_signals", "confidence", "redacted_summary", "evidence_segment_refs", "false_positive_override"}
    if not required <= value.keys():
        raise ValueError("Context result is missing required fields")
    confidence = value["confidence"]
    if not isinstance(confidence, (int, float)) or isinstance(confidence, bool) or not 0 <= confidence <= 1:
        raise ValueError("confidence must be between 0 and 1")
    if not isinstance(value["redacted_summary"], str) or len(value["redacted_summary"]) > 500:
        raise ValueError("redacted_summary must be a string of at most 500 characters")
    if not isinstance(value["false_positive_override"], bool):
        raise ValueError("false_positive_override must be boolean")
    raw_signals, refs = value["detected_signals"], value["evidence_segment_refs"]
    if not isinstance(raw_signals, list) or not isinstance(refs, list) or not all(isinstance(ref, str) for ref in refs):
        raise ValueError("signals and evidence_segment_refs must be arrays")
    if not set(refs) <= known_segment_refs:
        raise ValueError("context result referenced an unknown transcript segment")
    signals = []
    for item in raw_signals:
        if not isinstance(item, dict) or set(item) != {"signal_id", "confidence", "evidence_segment_ref"}:
            raise ValueError("each signal needs signal_id, confidence, and evidence_segment_ref")
        sid, score, ref = item["signal_id"], item["confidence"], item["evidence_segment_ref"]
        if sid not in SIGNALS or ref not in known_segment_refs or ref not in refs:
            raise ValueError("signal must use a known ID and cite a supplied segment")
        if not isinstance(score, (int, float)) or isinstance(score, bool) or not 0 <= score <= 1:
            raise ValueError("signal confidence must be between 0 and 1")
        signals.append({"signal": sid, "confidence": float(score), "evidence_segment_ref": ref})
    reason = value.get("override_reason")
    if reason is not None and not isinstance(reason, str):
        raise ValueError("override_reason must be a string when supplied")
    return ContextJudgeResult(
        tuple(signals), float(confidence), redact_pii(value["redacted_summary"]), tuple(refs),
        value["false_positive_override"], redact_pii(reason) if reason else None,
    )


class ContextEngine:
    """Run a local model/rule review every ~12s or when score crosses 35.

    This component has no provider hook, credentials, network access, or API client.
    Transcript text is processed in-process and is never uploaded anywhere.
    """

    def __init__(self, classifier: NaiveBayesScamClassifier | None = None, interval_seconds: float = 12.0):
        self.classifier = classifier or default_classifier()
        self.interval_seconds = interval_seconds
        self._tasks: dict[str, asyncio.Task] = {}
        self._last_review: dict[str, float] = {}
        self._last_score: dict[str, float] = {}
        self._generation: dict[str, int] = {}

    async def maybe_review(self, session_id: str, turns: list[dict], local_score: float,
                           now: float | None = None) -> ContextJudgeResult | None:
        loop = asyncio.get_running_loop()
        current = loop.time() if now is None else now
        previous_score = self._last_score.get(session_id, 0.0)
        self._last_score[session_id] = local_score
        crossed_medium = previous_score < 35 <= local_score
        due = current - self._last_review.get(session_id, float("-inf")) >= self.interval_seconds
        if session_id in self._tasks and not self._tasks[session_id].done():
            return None
        if not crossed_medium and not due:
            return None
        generation = self._generation.get(session_id, 0) + 1
        self._generation[session_id] = generation
        self._last_review[session_id] = current
        snapshot = [dict(turn) for turn in turns]
        refs = {str(turn.get("segment_ref", "")) for turn in snapshot}

        async def run() -> ContextJudgeResult | None:
            try:
                raw = await asyncio.to_thread(self._review_window, snapshot)
                if self._generation.get(session_id) != generation:
                    return None
                return validate_judge_result(raw, refs)
            except (ValueError, TypeError, KeyError):
                return None

        task = asyncio.create_task(run())
        self._tasks[session_id] = task
        try:
            return await task
        finally:
            if self._tasks.get(session_id) is task:
                self._tasks.pop(session_id, None)

    def _review_window(self, turns: list[dict]) -> dict:
        detected = []
        references = []
        combined = []
        for turn in turns:
            text = str(turn.get("text", ""))
            ref = str(turn.get("segment_ref", ""))
            if not ref:
                continue
            references.append(ref)
            combined.append(text)
            findings = turn.get("findings") or classify_signals(text, str(turn.get("language", "en")))
            for finding in findings:
                sid = str(finding["signal"])
                detected.append({"signal_id": sid, "confidence": float(finding.get("confidence", 0.7)),
                                 "evidence_segment_ref": ref})

        # The corpus is English-only; never apply this model score to Tamil/Hindi turns.
        english_text = " ".join(str(t.get("text", "")) for t in turns if str(t.get("language", "en")).lower().split("-")[0] == "en")
        model_score = self.classifier.predict_scam_score(english_text) if english_text else 0.5
        ambiguous = {"ARTIFICIAL_URGENCY", "ACCOUNT_SUSPENSION_THREAT", "UNUSUAL_PAYMENT_REQUEST", "PERSONAL_DATA_EXTRACTION"}
        candidate_ids = {item["signal_id"] for item in detected}
        has_ambiguous = bool(candidate_ids & ambiguous)
        has_critical = bool(candidate_ids & {"OTP_SOLICITATION", "PIN_SOLICITATION"})
        override = has_ambiguous and not has_critical and model_score < 0.15
        if override:
            detected = [item for item in detected if item["signal_id"] not in ambiguous]
        local_ids = {item["signal_id"] for item in detected}
        labels = ", ".join(sorted({SIGNALS[sid].label for sid in local_ids if sid in SIGNALS}))
        if labels:
            summary = f"Local rules found: {labels}. Project model score: {model_score:.2f} (ranking score, not probability)."
        elif override:
            summary = f"Ambiguous phrase evidence was discounted with benign local context. Project model score: {model_score:.2f}."
        else:
            summary = f"No rule signal matched. Project model score: {model_score:.2f} (ranking score, not probability)."
        return {
            "detected_signals": detected,
            "confidence": max((float(item["confidence"]) for item in detected), default=0.5),
            "redacted_summary": redact_pii(summary),
            "evidence_segment_refs": references,
            "false_positive_override": override,
            "override_reason": "The local project model found little scam-like context." if override else None,
        }

    def mark_window_changed(self, session_id: str) -> None:
        """Invalidate an outstanding result if a newer transcript window arrives."""
        self._generation[session_id] = self._generation.get(session_id, 0) + 1

    def clear_session(self, session_id: str) -> None:
        self._generation[session_id] = self._generation.get(session_id, 0) + 1
        task = self._tasks.pop(session_id, None)
        if task and not task.done():
            task.cancel()
        self._last_review.pop(session_id, None)
        self._last_score.pop(session_id, None)
