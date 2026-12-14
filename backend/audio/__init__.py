"""Guardian Shield AI - Module A: Speech Intelligence (Member 1).

Required interfaces from the team spec:

    load_speech_model(language)
    process_audio_chunk(audio_bytes)
    detect_language(audio_bytes)
    identify_speaker(audio_chunk)
    transcribe(audio_chunk)

audio_bytes / audio_chunk: 16 kHz mono little-endian 16-bit PCM bytes
(what Android AudioRecord produces) or a float32 numpy array in [-1, 1].

For anything beyond a single default session, use SpeechEngine and
AudioSession from backend.audio.audio_streamer directly.
"""

from __future__ import annotations

import numpy as np

from .audio_streamer import AudioSession, SpeechEngine
from .capture import load_wav, pcm16_bytes_to_float
from .settings import AudioSettings

__all__ = [
    "load_speech_model", "process_audio_chunk", "detect_language", "identify_speaker",
    "transcribe", "start_session", "end_session", "SpeechEngine", "AudioSession", "AudioSettings",
]

_engine: SpeechEngine | None = None
_session: AudioSession | None = None


def _as_float(audio) -> np.ndarray:
    if isinstance(audio, (bytes, bytearray, memoryview)):
        return pcm16_bytes_to_float(bytes(audio))
    return np.asarray(audio, dtype=np.float32)


def load_speech_model(language: str = "en", settings: AudioSettings | None = None) -> SpeechEngine:
    """Load VAD, ASR, language-ID and speaker models. language: en, ta, hi or auto."""
    global _engine
    if _engine is None:
        _engine = SpeechEngine(settings)
    if language not in ("auto", None) and hasattr(_engine.recognizer, "load"):
        _engine.recognizer.load(language)
    return _engine


def _get_engine() -> SpeechEngine:
    return _engine or load_speech_model()


def start_session(session_id: str, on_event=None) -> AudioSession:
    global _session
    if _session is not None and not _session.closed:
        _session.close()
    _session = AudioSession(_get_engine(), session_id, on_event)
    return _session


def end_session() -> list[dict]:
    """Finalize and clear the default session (privacy: drops all buffered audio)."""
    global _session
    if _session is None:
        return []
    events = _session.close()
    _session = None
    return events


def process_audio_chunk(audio_bytes, session_id: str = "session_default") -> list[dict]:
    """Feed one chunk of live audio. Returns any transcript events produced."""
    global _session
    if _session is None or _session.closed or _session.session_id != session_id:
        start_session(session_id)
    return _session.process_chunk(_as_float(audio_bytes))


def detect_language(audio_bytes) -> str:
    return _get_engine().language.from_audio(_as_float(audio_bytes))


def identify_speaker(audio_chunk) -> str:
    """Label without changing the session's speaker clusters."""
    return _get_engine().speakers.identify(_as_float(audio_chunk), update=False).label


def transcribe(audio_chunk, language: str = "auto") -> dict:
    eng = _get_engine()
    audio = _as_float(audio_chunk)
    lang = eng.language.from_audio(audio) if language == "auto" else language
    tr = eng.recognizer.transcribe(audio, lang if lang not in ("unknown", "") else "en")
    return {"text": tr.text, "language": eng.language.resolve(lang, tr.text), "confidence": tr.confidence}
