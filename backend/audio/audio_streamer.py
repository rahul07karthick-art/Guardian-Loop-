"""Streaming speech pipeline: audio chunks in, transcript events out.

    chunks -> VAD -> (per turn) language ID -> Whisper ASR -> speaker label -> TranscriptEvent

Event rules (match the bridge, which rejects any transcript whose sequence
is not higher than the last one it accepted for that session):
- sequence increases by 1 for every event sent, partial or final;
- while a turn is still being spoken, partial updates (is_final=false) are
  sent every GS_PARTIAL_INTERVAL seconds, only when the text has changed;
- each turn ends with exactly one final event (is_final=true). A final
  replaces every partial sent since the previous final. Consumers that score
  turns (Member 2) count finals only;
- timestamp is the UTC time the turn started, so a turn's partials and its
  final carry the same timestamp.

Privacy: audio is held in memory only for the turn being processed plus a
short rolling buffer. close() clears everything. Nothing is written to disk.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable

import numpy as np

from .capture import pcm16_bytes_to_float
from .events import make_transcript_event, validate_transcript_event
from .language_detector import LanguageDetector
from .settings import SAMPLE_RATE, AudioSettings
from .speaker_diarization import SpeakerIdentifier
from .speech_recognizer import MockRecognizer, create_recognizer
from .vad import SpeechSegment, create_vad

log = logging.getLogger(__name__)

EventCallback = Callable[[dict], None]


class SpeechEngine:
    """Loaded models, shared by sessions. Load once at startup (model loading takes a few seconds)."""

    def __init__(self, settings: AudioSettings | None = None, mock_script=None):
        self.settings = settings or AudioSettings()
        self.recognizer = create_recognizer(self.settings, mock_script)
        self.language = LanguageDetector(self.settings)
        self.speakers = SpeakerIdentifier(self.settings)
        if not isinstance(self.recognizer, MockRecognizer):
            default = self.settings.language if self.settings.language != "auto" else "en"
            self.recognizer.load(default)

    def new_vad(self):
        return create_vad(self.settings)

    def describe(self) -> dict:
        return {
            "backend": self.settings.backend,
            "recognizer": self.recognizer.name,
            "vad": create_vad(self.settings).name,
            "speaker_embeddings": self.speakers.available,
            "enrolled": sorted(self.speakers.enrolled),
            "language_mode": self.settings.language,
        }


@dataclass
class AudioSession:
    engine: SpeechEngine
    session_id: str
    on_event: EventCallback | None = None
    session_start: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    validate: bool = True
    emit_partials: bool = True
    source: str | None = None      # "MICROPHONE" when audio comes from the phone via the bridge

    def __post_init__(self):
        self.vad = self.engine.new_vad()
        self.engine.speakers.reset_session()
        self.sequence = 0          # last sequence number sent (partials and finals)
        self.closed = False
        self._consumed = 0
        self._hist = np.zeros(0, dtype=np.float32)
        self._hist_ch: np.ndarray | None = None
        self._hist_start = 0
        self._keep = int((self.engine.settings.max_speech_s + 5) * SAMPLE_RATE)
        self._partial_turn_start: int | None = None
        self._last_partial_at = 0
        self._last_partial_text = ""
        self._last_language = self.engine.settings.language if self.engine.settings.language != "auto" else None
        self.stats = {"turns": 0, "partials": 0, "asr_seconds": 0.0, "audio_seconds": 0.0}

    # ---- buffers -------------------------------------------------------------

    def _append(self, samples: np.ndarray, channels: np.ndarray | None):
        self._hist = np.concatenate([self._hist, samples])
        if channels is not None:
            self._hist_ch = channels if self._hist_ch is None else np.concatenate([self._hist_ch, channels], axis=1)
        extra = len(self._hist) - self._keep
        if extra > 0:
            self._hist = self._hist[extra:]
            if self._hist_ch is not None:
                self._hist_ch = self._hist_ch[:, extra:]
            self._hist_start += extra

    def _slice(self, start: int, end: int) -> tuple[np.ndarray, np.ndarray | None]:
        a, b = max(0, start - self._hist_start), max(0, end - self._hist_start)
        ch = self._hist_ch[:, a:b] if self._hist_ch is not None else None
        return self._hist[a:b], ch

    # ---- input ---------------------------------------------------------------

    def process_chunk(self, samples: np.ndarray, channels: np.ndarray | None = None) -> list[dict]:
        """Feed 16 kHz mono float32 audio (any chunk size). Returns events produced."""
        if self.closed:
            raise RuntimeError("session is closed")
        samples = np.asarray(samples, dtype=np.float32)
        self._append(samples, channels)
        self._consumed += len(samples)
        self.stats["audio_seconds"] = self._consumed / SAMPLE_RATE
        events = []
        for seg in self.vad.accept(samples):
            events.append(self._final(seg))
        if self.emit_partials:
            p = self._maybe_partial()
            if p:
                events.append(p)
        return [e for e in events if e]

    def process_pcm16(self, audio_bytes: bytes, sample_rate: int = SAMPLE_RATE, channels: int = 1) -> list[dict]:
        return self.process_chunk(pcm16_bytes_to_float(audio_bytes, sample_rate, channels))

    def close(self) -> list[dict]:
        """End of session: finalize the last turn, then clear all audio from memory."""
        if self.closed:
            return []
        events = [self._final(seg) for seg in self.vad.flush()]
        self.closed = True
        self._hist = np.zeros(0, dtype=np.float32)
        self._hist_ch = None
        self.engine.speakers.reset_session()
        return [e for e in events if e]

    # ---- turn processing -----------------------------------------------------

    def _emit(self, event: dict) -> dict:
        if self.validate:
            validate_transcript_event(event)
        if self.on_event:
            self.on_event(event)
        return event

    def _recognize(self, audio: np.ndarray, channels, final: bool):
        eng = self.engine
        t0 = time.perf_counter()
        if isinstance(eng.recognizer, MockRecognizer):
            turn = eng.recognizer.peek_turn()
            tr = eng.recognizer.transcribe(audio, final=final)
            speaker, language = turn.get("speaker", "UNKNOWN"), tr.language
        else:
            audio_lang = eng.language.from_audio(audio, self._last_language) if final else (self._last_language or "unknown")
            asr_lang = audio_lang if audio_lang not in ("unknown", "") else (self._last_language or "en")
            tr = eng.recognizer.transcribe(audio, asr_lang)
            language = eng.language.resolve(audio_lang, tr.text)
            speaker = eng.speakers.identify(audio, channels, update=final).label
            if final and audio_lang in ("en", "ta", "hi"):
                self._last_language = audio_lang
        self.stats["asr_seconds"] += time.perf_counter() - t0
        return tr, speaker, language

    def _final(self, seg: SpeechSegment) -> dict | None:
        self._partial_turn_start, self._last_partial_text = None, ""
        if seg.duration_s < 0.2:
            return None
        # VAD tends to clip the first consonant; prepend a short pre-roll from the buffer.
        pre = int(self.engine.settings.preroll_s * SAMPLE_RATE)
        start = max(self._hist_start, seg.start_sample - pre)
        end = seg.start_sample + len(seg.samples)
        audio, channels = self._slice(start, end)
        if len(audio) < len(seg.samples):
            audio, channels = seg.samples, None
        tr, speaker, language = self._recognize(audio, channels, final=True)
        if not tr.text:
            return None  # silence or noise that produced no words: no turn
        self.sequence += 1
        self.stats["turns"] += 1
        return self._emit(make_transcript_event(
            session_id=self.session_id, sequence=self.sequence, session_start=self.session_start,
            offset_s=seg.start_s, speaker=speaker, language=language, text=tr.text,
            confidence=tr.confidence, is_final=True, source=self.source))

    def _maybe_partial(self) -> dict | None:
        start = self.vad.speech_start_sample if self.vad.in_speech else None
        if start is None:
            return None
        if self._last_language in ("hi", "ta") and not self.engine.settings.indic_partials:
            return None
        if self._partial_turn_start != start:
            self._partial_turn_start, self._last_partial_at, self._last_partial_text = start, start, ""
        interval = int(self.engine.settings.partial_interval_s * SAMPLE_RATE)
        if self._consumed - self._last_partial_at < interval:
            return None
        self._last_partial_at = self._consumed
        audio, channels = self._slice(start, self._consumed)
        tr, speaker, language = self._recognize(audio, channels, final=False)
        if not tr.text or tr.text == self._last_partial_text:
            return None
        self._last_partial_text = tr.text
        self.stats["partials"] += 1
        self.sequence += 1
        return self._emit(make_transcript_event(
            session_id=self.session_id, sequence=self.sequence, session_start=self.session_start,
            offset_s=start / SAMPLE_RATE, speaker=speaker, language=language, text=tr.text,
            confidence=tr.confidence, is_final=False, source=self.source))
