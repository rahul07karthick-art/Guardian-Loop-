"""Speech-to-text.

Primary: Whisper (multilingual) through sherpa-onnx, fully offline.
English is the primary target. Tamil and Hindi work through the same model
but quality with the tiny model is limited; swap in a larger Whisper or a
dedicated Indic model through GS_WHISPER_DIR once it has been tested.

Mock: returns scripted lines in order, so other members can run the
pipeline without downloading any model.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .settings import SAMPLE_RATE, AudioSettings

log = logging.getLogger(__name__)


@dataclass
class Transcription:
    text: str
    language: str
    confidence: float  # heuristic quality score 0..1, NOT a calibrated probability


def estimate_confidence(text: str, duration_s: float) -> float:
    """Heuristic transcript quality score.

    sherpa-onnx does not expose Whisper token probabilities, so we score
    the things that usually go wrong: empty output, very short audio,
    repetition loops (a Whisper hallucination pattern), and an implausible
    amount of text for the audio length.
    """
    t = text.strip()
    if not t:
        return 0.0
    score = 0.95
    words = t.split()
    if duration_s < 0.6:
        score -= 0.25
    if len(words) >= 4:
        uniq = len(set(w.lower() for w in words)) / len(words)
        if uniq < 0.5:
            score -= 0.4
    cps = len(t) / max(duration_s, 0.1)
    if cps > 30 or (duration_s > 3 and cps < 2):
        score -= 0.25
    if re.fullmatch(r"[\W_]+", t):
        score -= 0.5
    return round(float(min(max(score, 0.05), 0.99)), 2)


_HALLUCINATIONS = {
    "thank you.", "thanks for watching!", "thank you for watching.", "you", ".", "bye.",
}


# a word or short phrase repeated 3+ times in a row (works for Devanagari/Tamil too)
_LOOP = re.compile(r"(?<!\S)(\S+(?:\s+\S+){0,2}?)(?:\s+\1(?!\S)){2,}")


# the same 2-20 characters repeated 3+ times with no spaces ("நான்தான்தான்தான்...")
_CHAR_LOOP = re.compile(r"(\S{2,20}?)\1{2,}")
# letters we expect in this project: Latin, Tamil, Devanagari
_EXPECTED = re.compile(r"[A-Za-z\u0B80-\u0BFF\u0900-\u097F]")
_LETTER = re.compile(r"[^\W\d_]")


def clean_text(text: str) -> str:
    """Whitespace cleanup, drop known silence hallucinations, collapse repetition loops."""
    t = re.sub(r"\s+", " ", text).strip()
    if t.lower() in _HALLUCINATIONS:
        return ""
    letters = _LETTER.findall(t)
    if letters and len(_EXPECTED.findall(t)) / len(letters) < 0.5:
        return ""  # mostly another script (e.g. Greek, Japanese): a misrecognition, not speech we support
    t = _LOOP.sub(r"\1", t)
    return _CHAR_LOOP.sub(r"\1", t)


class WhisperRecognizer:
    name = "whisper"

    def __init__(self, settings: AudioSettings):
        self.settings = settings
        self._by_lang: dict[str, object] = {}

    def load(self, language: str = "en"):
        """Load (and cache) a recognizer for one language. "" means Whisper auto-detect."""
        lang = "" if language in ("auto", None) else language
        if lang not in self._by_lang:
            import sherpa_onnx as so
            s = self.settings
            prefix = s.prefix_for(lang)
            enc, dec, tok = s.whisper_file("encoder", prefix), s.whisper_file("decoder", prefix), s.tokens_for(prefix)
            for p in (enc, dec, tok):
                if not Path(p).exists():
                    raise FileNotFoundError(f"Whisper model file missing: {p}. Run: python -m backend.audio.download_models")
            self._by_lang[lang] = so.OfflineRecognizer.from_whisper(
                encoder=str(enc),
                decoder=str(dec),
                tokens=str(tok),
                language=lang,
                task="transcribe",
                num_threads=s.num_threads,
            )
            log.info("Loaded Whisper %s for language=%r", prefix, lang or "auto")
        return self._by_lang[lang]

    def transcribe(self, samples: np.ndarray, language: str = "en") -> Transcription:
        rec = self.load(language)
        stream = rec.create_stream()
        # sherpa-onnx caps Whisper output at 6 tokens per second of audio by default,
        # which cuts off fast English and almost all Devanagari/Tamil text (more tokens per word).
        cap = self.settings.max_tokens_per_second_indic if language in ("hi", "ta") \
            else self.settings.max_tokens_per_second
        try:
            stream.set_option("max_tokens_per_second", str(cap))
        except Exception:  # older sherpa-onnx without per-stream options
            pass
        stream.accept_waveform(SAMPLE_RATE, samples.astype(np.float32))
        rec.decode_stream(stream)
        res = stream.result
        raw = re.sub(r"\s+", " ", res.text).strip()
        text = clean_text(res.text)
        detected = (getattr(res, "lang", "") or "").strip("<|>") or language
        return Transcription(text, detected if language in ("auto", "") else language,
                             estimate_confidence(raw, len(samples) / SAMPLE_RATE) if text else 0.0)


class MockRecognizer:
    """Returns lines from a script file in order. One line per VAD segment.

    Script format (JSON): {"turns": [{"speaker": "...", "language": "en", "text": "..."}]}
    """

    name = "mock"

    def __init__(self, script: str | Path | dict | None = None):
        if isinstance(script, (str, Path)):
            script = json.loads(Path(script).read_text(encoding="utf-8"))
        self.turns = (script or {}).get("turns", [])
        self._i = 0

    def load(self, language: str = "en"):
        return self

    def peek_turn(self) -> dict:
        if self._i < len(self.turns):
            return self.turns[self._i]
        return {"speaker": "UNKNOWN", "language": "en", "text": ""}

    def transcribe(self, samples: np.ndarray, language: str = "en", final: bool = True) -> Transcription:
        turn = self.peek_turn()
        text = turn.get("text", "")
        if not final:  # partial: first half of the words
            words = text.split()
            text = " ".join(words[: max(1, len(words) // 2)])
        else:
            self._i += 1
        return Transcription(text, turn.get("language", "en"), 0.9 if text else 0.0)


def create_recognizer(settings: AudioSettings, mock_script=None):
    if settings.backend == "mock":
        return MockRecognizer(mock_script)
    return WhisperRecognizer(settings)
