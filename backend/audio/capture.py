"""Audio input and normalization.

Turns WAV files, raw PCM bytes, or a laptop microphone into 16 kHz mono
float32 in the range [-1, 1], which is what VAD, ASR and speaker models expect.

Raw audio stays in memory only. Nothing here writes audio to disk.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

import numpy as np
import soundfile as sf

from .settings import SAMPLE_RATE


@dataclass
class AudioClip:
    samples: np.ndarray          # mono float32, 16 kHz
    sample_rate: int
    channels: np.ndarray | None  # (n_channels, n_samples) at 16 kHz when the source was stereo
    source: str = ""

    @property
    def duration_s(self) -> float:
        return len(self.samples) / self.sample_rate


def resample(x: np.ndarray, src_rate: int, dst_rate: int = SAMPLE_RATE) -> np.ndarray:
    """Band-limited resampling via FFT. Good enough for speech, no extra dependency."""
    if src_rate == dst_rate or len(x) == 0:
        return x.astype(np.float32, copy=False)
    n_out = int(round(len(x) * dst_rate / src_rate))
    spec = np.fft.rfft(x.astype(np.float64))
    n_bins = n_out // 2 + 1
    if n_bins <= len(spec):
        spec = spec[:n_bins]
    else:
        spec = np.pad(spec, (0, n_bins - len(spec)))
    y = np.fft.irfft(spec, n=n_out) * (n_out / len(x))
    return y.astype(np.float32)


def normalize(x: np.ndarray, target_peak: float = 0.9, max_gain: float = 20.0) -> np.ndarray:
    """Remove DC offset and bring the peak to target_peak.

    Gain is capped so that near-silent input (pure noise) is not blown up.
    """
    x = np.asarray(x, dtype=np.float32)
    if x.size == 0:
        return x
    x = x - np.mean(x)
    peak = float(np.max(np.abs(x)))
    if peak < 1e-6:
        return x
    gain = min(target_peak / peak, max_gain)
    return np.clip(x * gain, -1.0, 1.0).astype(np.float32)


def to_mono(data: np.ndarray) -> tuple[np.ndarray, np.ndarray | None]:
    """Returns (mono, channels_or_None). data is (n,) or (n, ch)."""
    if data.ndim == 1:
        return data.astype(np.float32), None
    channels = data.T.astype(np.float32)
    if channels.shape[0] == 1:
        return channels[0], None
    return channels.mean(axis=0), channels


def load_wav(path: str | Path, do_normalize: bool = True) -> AudioClip:
    """Load any WAV/FLAC/OGG file into a 16 kHz mono clip.

    Stereo channels are kept separately because call recordings often put
    each party on its own channel, which gives reliable speaker labels.
    """
    data, sr = sf.read(str(path), dtype="float32", always_2d=False)
    mono, channels = to_mono(data)
    mono = resample(mono, sr)
    if channels is not None:
        channels = np.stack([resample(c, sr) for c in channels])
    if do_normalize:
        mono = normalize(mono)
        if channels is not None:
            # same gain on every channel so relative loudness is preserved
            channels = channels - channels.mean(axis=1, keepdims=True)
            peak = float(np.max(np.abs(channels))) or 1.0
            channels = np.clip(channels * min(0.9 / peak, 20.0), -1, 1).astype(np.float32)
    return AudioClip(samples=mono, sample_rate=SAMPLE_RATE, channels=channels, source=str(path))


def pcm16_bytes_to_float(audio_bytes: bytes, sample_rate: int = SAMPLE_RATE, channels: int = 1) -> np.ndarray:
    """Convert little-endian signed 16-bit PCM (what Android AudioRecord sends) to 16 kHz mono float32."""
    if len(audio_bytes) % 2:
        audio_bytes = audio_bytes[:-1]
    x = np.frombuffer(audio_bytes, dtype="<i2").astype(np.float32) / 32768.0
    if channels > 1:
        x = x[: len(x) - len(x) % channels].reshape(-1, channels).mean(axis=1)
    return resample(x, sample_rate)


def float_to_pcm16_bytes(x: np.ndarray) -> bytes:
    return (np.clip(x, -1, 1) * 32767).astype("<i2").tobytes()


def iter_chunks(samples: np.ndarray, chunk_s: float = 0.1, sample_rate: int = SAMPLE_RATE) -> Iterator[np.ndarray]:
    """Yield fixed-size chunks, as a live source would deliver them."""
    step = max(1, int(chunk_s * sample_rate))
    for i in range(0, len(samples), step):
        yield samples[i:i + step]


class MicrophoneSource:
    """Live laptop microphone input (optional; needs `pip install sounddevice`).

    The reliable demo path is a prerecorded WAV. Use this only for a live test
    with the user's consent.
    """

    def __init__(self, chunk_s: float = 0.1, device: int | str | None = None):
        try:
            import sounddevice as sd  # noqa: F401
        except ImportError as exc:  # pragma: no cover - optional
            raise RuntimeError("Microphone input needs: pip install sounddevice") from exc
        self.chunk = int(chunk_s * SAMPLE_RATE)
        self.device = device

    def chunks(self) -> Iterator[np.ndarray]:  # pragma: no cover - needs hardware
        import sounddevice as sd
        with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32",
                            blocksize=self.chunk, device=self.device) as stream:
            while True:
                data, _ = stream.read(self.chunk)
                yield data[:, 0].copy()
