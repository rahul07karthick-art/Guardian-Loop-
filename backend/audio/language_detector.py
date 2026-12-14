"""Language identification.

Two signals, combined:
1. Spoken language ID from audio (Whisper encoder via sherpa-onnx).
2. Script detection on the transcript text (Tamil and Devanagari Unicode
   blocks vs Latin). This catches the common case where audio LID is
   unsure but the transcript is clearly in Tamil or Hindi script, and it
   flags code-switched turns as "mixed".

Output codes: ISO 639-1 ("en", "ta", "hi", or another code Whisper reports),
"mixed" for code-switched text, "unknown" when nothing can be decided.

Known limitation: romanised Hindi or Tamil ("aapka account block ho jayega")
is written in Latin script, so text detection reports "en". Treat
code-switching as its own test case, as the spec says.
"""

from __future__ import annotations

import logging
import re

import numpy as np

from .settings import SAMPLE_RATE, SUPPORTED_LANGUAGES, AudioSettings

log = logging.getLogger(__name__)

_TAMIL = re.compile(r"[஀-௿]")
_DEVANAGARI = re.compile(r"[ऀ-ॿ]")
_LATIN = re.compile(r"[A-Za-z]")


def _word_script(word: str) -> str | None:
    counts = {"ta": len(_TAMIL.findall(word)), "hi": len(_DEVANAGARI.findall(word)), "en": len(_LATIN.findall(word))}
    best = max(counts, key=counts.get)
    return best if counts[best] else None


def detect_language_from_text(text: str, min_minority_words: int = 2, mixed_ratio: float = 0.25) -> str:
    """Script of the transcript, decided word by word.

    A turn is "mixed" only when a second script has at least 2 words and 25% of the
    words, so a single borrowed acronym ("मुझे OTP बताइए") stays Hindi.
    """
    words = [w for w in (_word_script(w) for w in text.split()) if w]
    if not words:
        return "unknown"
    counts = {k: words.count(k) for k in set(words)}
    ranked = sorted(counts, key=counts.get, reverse=True)
    if len(ranked) > 1:
        second = counts[ranked[1]]
        if second >= min_minority_words and second / len(words) >= mixed_ratio:
            return "mixed"
    return ranked[0]


class SpokenLanguageDetector:
    def __init__(self, settings: AudioSettings):
        import sherpa_onnx as so

        cfg = so.SpokenLanguageIdentificationConfig(
            whisper=so.SpokenLanguageIdentificationWhisperConfig(
                encoder=str(settings.whisper_file("encoder")),
                decoder=str(settings.whisper_file("decoder")),
            ),
            num_threads=settings.num_threads,
        )
        self._slid = so.SpokenLanguageIdentification(cfg)

    def detect(self, samples: np.ndarray) -> str:
        if len(samples) < SAMPLE_RATE // 2:
            return "unknown"
        stream = self._slid.create_stream()
        stream.accept_waveform(SAMPLE_RATE, samples.astype(np.float32))
        return self._slid.compute(stream) or "unknown"


class LanguageDetector:
    """Combines audio LID and text script detection."""

    def __init__(self, settings: AudioSettings):
        self.settings = settings
        self._spoken = None
        if settings.backend != "mock":
            try:
                self._spoken = SpokenLanguageDetector(settings)
            except Exception as exc:  # pragma: no cover - environment specific
                log.warning("Spoken language ID unavailable (%s); using text detection only", exc)

    def from_audio(self, samples: np.ndarray, previous: str | None = None) -> str:
        """Spoken language of one turn.

        Whisper guesses wildly on short turns ("ok", "yes", a number), so turns under
        GS_LID_MIN_SECONDS keep the conversation's previous language, and any guess
        outside the supported languages (en, ta, hi) falls back to it as well.
        """
        if self.settings.language != "auto":
            return self.settings.language
        if self._spoken is None:
            return previous or "unknown"
        if previous and len(samples) < self.settings.lid_min_seconds * SAMPLE_RATE:
            return previous
        lang = self._spoken.detect(samples)
        if lang not in SUPPORTED_LANGUAGES:
            return previous or "en"
        return lang

    def resolve(self, audio_lang: str, text: str) -> str:
        """Final language for a turn."""
        text_lang = detect_language_from_text(text)
        if text_lang in ("mixed", "ta", "hi"):
            return text_lang           # script evidence is strong
        if audio_lang in ("ta", "hi") and text_lang == "en":
            # Whisper switched to Latin letters (English words or numbers inside a Tamil/Hindi call)
            return "mixed" if len(text.split()) >= 3 else audio_lang
        if audio_lang not in ("unknown", ""):
            return audio_lang
        return text_lang
