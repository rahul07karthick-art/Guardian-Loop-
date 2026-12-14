"""Speech adapter for Member 3's AI worker.

Run on the laptop that does speech and scam intelligence (Laptop 1):

    python -m backend.bridge.ai_worker --adapter backend.audio.adapter:handle --url ws://<bridge-ip>:8000

What it does with each message the bridge sends to the AI role:

- audio_chunk (16 kHz mono PCM from the phone): runs VAD, Whisper and speaker
  labelling, and returns transcript events (source MICROPHONE). The bridge
  forwards them to the phone as live captions.
- transcript from the phone (Samsung call captions): no speech work needed;
  passed straight to the intelligence hook.
- session_ended: finalizes and clears the session's audio from memory.

Every final transcript is also handed to Member 2's intelligence adapter when
GS_INTELLIGENCE_ADAPTER is set (for example backend.intelligence.adapter:handle).
Whatever that returns (risk_update events) is sent back to the bridge together
with the transcripts.

Settings (environment):
    GS_ELDERLY_ENROLLMENT_WAV   5-10 s WAV of the elderly user's voice, for speaker labels
    GS_INTELLIGENCE_ADAPTER     module:function of Member 2's adapter
    GS_AUDIO_PRELOAD            1 (default) loads models when the worker starts
    GS_AUDIO_PARTIALS           1 (default) sends partial captions while a turn is spoken
    plus every GS_* setting in settings.py

Privacy: audio and transcript text are never written to disk or logged here.
"""

from __future__ import annotations

import asyncio
import importlib
import inspect
import logging
import os
import threading
from datetime import datetime, timedelta, timezone

from .audio_streamer import AudioSession, SpeechEngine
from .capture import load_wav
from .settings import SAMPLE_RATE, AudioSettings

log = logging.getLogger(__name__)

# If the phone's capture pauses (2-minute limit, user taps Stop then Record again),
# audio time falls behind real time. Re-anchor when the gap exceeds this.
REANCHOR_GAP_S = 2.0

_lock = threading.Lock()
_engine: SpeechEngine | None = None
_sessions: dict[str, AudioSession] = {}
_intelligence = None
_intelligence_loaded = False


def _load_engine() -> SpeechEngine:
    global _engine
    with _lock:
        if _engine is None:
            settings = AudioSettings()
            _engine = SpeechEngine(settings, mock_script=settings.mock_script or None)
            wav = os.environ.get("GS_ELDERLY_ENROLLMENT_WAV")
            if wav:
                ok = _engine.speakers.enroll("ELDERLY_USER", load_wav(wav).samples)
                print(f"Speech adapter: elderly voice enrollment {'loaded' if ok else 'FAILED'}")
            print(f"Speech adapter ready: {_engine.describe()}")
        return _engine


def _intelligence_hook():
    """Member 2's adapter, loaded once from GS_INTELLIGENCE_ADAPTER (optional)."""
    global _intelligence, _intelligence_loaded
    if not _intelligence_loaded:
        _intelligence_loaded = True
        target = os.environ.get("GS_INTELLIGENCE_ADAPTER", "").strip()
        if target:
            module, name = target.split(":", 1)
            _intelligence = getattr(importlib.import_module(module), name)
            print(f"Speech adapter: final transcripts go to {target}")
    return _intelligence


async def _call_intelligence(event: dict) -> list[dict]:
    hook = _intelligence_hook()
    if hook is None:
        return []
    try:
        result = hook(event)
        if inspect.isawaitable(result):
            result = await result
    except Exception:
        # Never log the exception text: it may contain transcript content.
        print("Speech adapter: intelligence adapter failed for one event; continuing.")
        return []
    if result is None:
        return []
    return result if isinstance(result, list) else [result]


def _parse_ts(value: str) -> datetime:
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return datetime.now(timezone.utc)


def _partials_enabled() -> bool:
    return os.environ.get("GS_AUDIO_PARTIALS", "1") == "1"


def _on_audio(event: dict) -> list[dict]:
    engine = _load_engine()
    sid = event["session_id"]
    chunk_time = _parse_ts(event.get("timestamp", ""))
    with _lock:
        session = _sessions.get(sid)
        if session is None or session.closed:
            session = AudioSession(engine, sid, session_start=chunk_time,
                                   emit_partials=_partials_enabled(), source="MICROPHONE")
            _sessions[sid] = session
        else:
            audio_time = session.session_start + timedelta(seconds=session._consumed / SAMPLE_RATE)
            gap = (chunk_time - audio_time).total_seconds()
            if gap > REANCHOR_GAP_S:
                session.session_start += timedelta(seconds=gap)
        return session.process_pcm16(event["pcm_bytes"])


def _on_end(session_id: str) -> list[dict]:
    with _lock:
        session = _sessions.pop(session_id, None)
    return session.close() if session else []


async def handle(event: dict):
    """Entry point for backend.bridge.ai_worker --adapter backend.audio.adapter:handle."""
    kind = event.get("event_type")
    if kind == "audio_chunk":
        transcripts = await asyncio.to_thread(_on_audio, event)
        out = list(transcripts)
        for t in transcripts:
            if t["is_final"]:
                out += await _call_intelligence(t)
        return out or None
    if kind == "transcript":
        # Already text (e.g. Samsung call captions): nothing for speech to do.
        out = await _call_intelligence(event)
        return out or None
    if kind == "session_ended":
        # Flush the last turn to intelligence so it is scored, then clear everything.
        # The bridge has already closed the session, so nothing is sent back.
        for t in await asyncio.to_thread(_on_end, event["session_id"]):
            if t["is_final"]:
                await _call_intelligence(t)
        await _call_intelligence(event)
        return None
    return None


def reset() -> None:
    """Drop all sessions and loaded models (tests)."""
    global _engine, _intelligence, _intelligence_loaded
    with _lock:
        for s in _sessions.values():
            s.close()
        _sessions.clear()
        _engine = None
    _intelligence, _intelligence_loaded = None, False


if os.environ.get("GS_AUDIO_PRELOAD", "1") == "1":
    threading.Thread(target=_load_engine, name="speech-preload", daemon=True).start()
