"""Shared helpers for the Member 1 speech tests (run: python -m unittest discover -s tests/audio -v)."""

import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SAMPLES = ROOT / "backend" / "audio" / "samples"
MODELS = ROOT / "models"

HAVE_MODELS = (MODELS / "silero_vad.onnx").exists() and (MODELS / "sherpa-onnx-whisper-base").exists()
HAVE_SMALL = (MODELS / "sherpa-onnx-whisper-small").exists()
NO_MODELS_REASON = "models not downloaded (python -m backend.audio.download_models)"


def load_script(name: str) -> dict:
    return json.loads((SAMPLES / f"{name}.script.json").read_text(encoding="utf-8"))


def speech_available() -> bool:
    """True when models exist AND the speech engine can load (an office laptop may block its DLL)."""
    if not HAVE_MODELS:
        return False
    try:
        import sherpa_onnx  # noqa: F401
        return True
    except ImportError:
        return False


def mock_settings():
    from backend.audio.settings import AudioSettings
    old = os.environ.get("GS_AUDIO_BACKEND")
    os.environ["GS_AUDIO_BACKEND"] = "mock"
    try:
        return AudioSettings()
    finally:
        if old is None:
            os.environ.pop("GS_AUDIO_BACKEND")
        else:
            os.environ["GS_AUDIO_BACKEND"] = old
