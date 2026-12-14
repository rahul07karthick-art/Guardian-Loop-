"""Audio module settings.

Everything is configurable through environment variables so that the
same code runs on Laptop 1, in CI, and in mock mode without edits.
Paths are relative to the repository root unless absolute.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

SAMPLE_RATE = 16_000  # every model in this module expects 16 kHz mono float32
SUPPORTED_LANGUAGES = ("en", "ta", "hi")
SPEAKER_VALUES = ("UNKNOWN_CALLER", "ELDERLY_USER", "GUARDIAN", "UNKNOWN")


def _path(env: str, default: str) -> Path:
    p = Path(os.environ.get(env, default))
    return p if p.is_absolute() else REPO_ROOT / p


def _float(env: str, default: float) -> float:
    return float(os.environ.get(env, default))


@dataclass
class AudioSettings:
    # "sherpa" uses the real offline models; "mock" needs no models at all.
    backend: str = field(default_factory=lambda: os.environ.get("GS_AUDIO_BACKEND", "sherpa"))
    # Mock mode only: .script.json whose lines are returned in order, one per detected turn.
    mock_script: str = field(default_factory=lambda: os.environ.get("GS_MOCK_SCRIPT", ""))
    models_dir: Path = field(default_factory=lambda: _path("GS_MODELS_DIR", "models"))

    # Whisper multilingual model (English first; Tamil/Hindi best-effort).
    # base is the default: tested to run ~6x faster than real time on 2 CPU cores.
    # Use tiny on slow laptops, small for better accuracy if the laptop keeps up.
    whisper_prefix: str = field(default_factory=lambda: os.environ.get("GS_WHISPER_PREFIX", "base"))
    whisper_dir: Path = field(default_factory=lambda: _path(
        "GS_WHISPER_DIR", f"models/sherpa-onnx-whisper-{os.environ.get('GS_WHISPER_PREFIX', 'base')}"))
    # Models tried, in order, for Hindi/Tamil turns; the first one downloaded is used.
    # turbo gave the clearest Tamil scam words on a real call; small also writes Devanagari/Tamil;
    # base writes Hindi in Urdu script. Set GS_WHISPER_PREFIX_INDIC to force one.
    whisper_prefix_indic: str = field(default_factory=lambda: os.environ.get("GS_WHISPER_PREFIX_INDIC", "turbo,small"))
    use_int8: bool = field(default_factory=lambda: os.environ.get("GS_WHISPER_INT8", "1") == "1")

    silero_vad: Path = field(default_factory=lambda: _path("GS_SILERO_VAD", "models/silero_vad.onnx"))
    speaker_embedding: Path = field(default_factory=lambda: _path(
        "GS_SPEAKER_EMBEDDING", "models/speaker/3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx"))
    speaker_segmentation: Path = field(default_factory=lambda: _path(
        "GS_SPEAKER_SEGMENTATION", "models/speaker/sherpa-onnx-pyannote-segmentation-3-0/model.onnx"))

    # Turns shorter than this keep the previous turn's language instead of running language ID.
    lid_min_seconds: float = field(default_factory=lambda: _float("GS_LID_MIN_SECONDS", 2.0))
    # Default language: "auto" runs spoken language ID per turn.
    language: str = field(default_factory=lambda: os.environ.get("GS_LANGUAGE", "auto"))

    # VAD tuning.
    vad_threshold: float = field(default_factory=lambda: _float("GS_VAD_THRESHOLD", 0.5))
    min_silence_s: float = field(default_factory=lambda: _float("GS_VAD_MIN_SILENCE", 0.5))
    min_speech_s: float = field(default_factory=lambda: _float("GS_VAD_MIN_SPEECH", 0.25))
    max_speech_s: float = field(default_factory=lambda: _float("GS_VAD_MAX_SPEECH", 15.0))

    # How often a partial (is_final=false) update is emitted for a turn in progress.
    # Audio kept before each VAD segment start so the first syllable is not lost.
    preroll_s: float = field(default_factory=lambda: _float("GS_VAD_PREROLL", 0.25))
    # Partial updates for Hindi/Tamil re-run the slower model; off by default so it keeps up in real time.
    indic_partials: bool = field(default_factory=lambda: os.environ.get("GS_INDIC_PARTIALS", "0") == "1")
    partial_interval_s: float = field(default_factory=lambda: _float("GS_PARTIAL_INTERVAL", 2.0))

    # Speaker handling.
    speaker_threshold: float = field(default_factory=lambda: _float("GS_SPEAKER_THRESHOLD", 0.5))
    # Role given to the first unknown voice when no elderly enrollment exists.
    first_speaker_role: str = field(default_factory=lambda: os.environ.get("GS_FIRST_SPEAKER_ROLE", "UNKNOWN"))
    # Stereo call recordings: which channel carries which party.
    stereo_left_role: str = field(default_factory=lambda: os.environ.get("GS_STEREO_LEFT", "UNKNOWN_CALLER"))
    stereo_right_role: str = field(default_factory=lambda: os.environ.get("GS_STEREO_RIGHT", "ELDERLY_USER"))

    # Whisper decode limits (tokens per second of audio). Higher for Hindi/Tamil scripts.
    max_tokens_per_second: int = field(default_factory=lambda: int(os.environ.get("GS_MAX_TOKENS_PER_S", "12")))
    max_tokens_per_second_indic: int = field(default_factory=lambda: int(os.environ.get("GS_MAX_TOKENS_PER_S_INDIC", "20")))

    num_threads: int = field(default_factory=lambda: int(os.environ.get("GS_NUM_THREADS", "2")))

    def prefix_for(self, language: str) -> str:
        if language in ("hi", "ta"):
            for prefix in filter(None, (p.strip() for p in self.whisper_prefix_indic.split(","))):
                if (self.models_dir / f"sherpa-onnx-whisper-{prefix}").exists():
                    return prefix
        return self.whisper_prefix

    def _dir_for(self, prefix: str) -> Path:
        return self.whisper_dir if prefix == self.whisper_prefix else self.models_dir / f"sherpa-onnx-whisper-{prefix}"

    def whisper_file(self, part: str, prefix: str | None = None) -> Path:
        prefix = prefix or self.whisper_prefix
        suffix = ".int8.onnx" if self.use_int8 else ".onnx"
        return self._dir_for(prefix) / f"{prefix}-{part}{suffix}"

    def tokens_for(self, prefix: str | None = None) -> Path:
        prefix = prefix or self.whisper_prefix
        return self._dir_for(prefix) / f"{prefix}-tokens.txt"

    @property
    def whisper_tokens(self) -> Path:
        return self.tokens_for()
