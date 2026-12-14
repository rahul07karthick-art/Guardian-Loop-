"""Voice activity detection.

Primary: Silero VAD through sherpa-onnx (offline, ~600 KB model).
Fallback: a simple energy detector, used in mock mode or when the model
file is missing, so the pipeline never fails to start.

Both expose the same interface:
    accept(samples) -> list[SpeechSegment]   # finished segments only
    in_speech                                 # a turn is in progress
    speech_start_sample                       # absolute start of that turn
    flush() -> list[SpeechSegment]            # end of session
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import numpy as np

from .settings import SAMPLE_RATE, AudioSettings

log = logging.getLogger(__name__)


@dataclass
class SpeechSegment:
    start_sample: int     # absolute position in the session stream
    samples: np.ndarray

    @property
    def start_s(self) -> float:
        return self.start_sample / SAMPLE_RATE

    @property
    def end_s(self) -> float:
        return (self.start_sample + len(self.samples)) / SAMPLE_RATE

    @property
    def duration_s(self) -> float:
        return len(self.samples) / SAMPLE_RATE


class SileroVAD:
    name = "silero"

    def __init__(self, settings: AudioSettings):
        import sherpa_onnx as so

        cfg = so.VadModelConfig()
        cfg.silero_vad.model = str(settings.silero_vad)
        cfg.silero_vad.threshold = settings.vad_threshold
        cfg.silero_vad.min_silence_duration = settings.min_silence_s
        cfg.silero_vad.min_speech_duration = settings.min_speech_s
        cfg.silero_vad.max_speech_duration = settings.max_speech_s
        cfg.silero_vad.window_size = 512
        cfg.sample_rate = SAMPLE_RATE
        cfg.num_threads = 1
        self._vad = so.VoiceActivityDetector(cfg, buffer_size_in_seconds=120)
        self._window = 512
        self._pending = np.zeros(0, dtype=np.float32)
        self._consumed = 0              # samples fed to the model so far
        self._lead = int(settings.min_speech_s * SAMPLE_RATE) + 2 * self._window
        self.speech_start_sample: int | None = None

    @property
    def in_speech(self) -> bool:
        return self.speech_start_sample is not None

    def _drain(self) -> list[SpeechSegment]:
        out = []
        while not self._vad.empty():
            seg = self._vad.front
            out.append(SpeechSegment(int(seg.start), np.array(seg.samples, dtype=np.float32)))
            self._vad.pop()
        return out

    def accept(self, samples: np.ndarray) -> list[SpeechSegment]:
        self._pending = np.concatenate([self._pending, samples.astype(np.float32)])
        out: list[SpeechSegment] = []
        while len(self._pending) >= self._window:
            frame, self._pending = self._pending[: self._window], self._pending[self._window:]
            self._vad.accept_waveform(frame)
            self._consumed += self._window
            detected = self._vad.is_speech_detected()
            if detected and self.speech_start_sample is None:
                self.speech_start_sample = max(0, self._consumed - self._lead)
            done = self._drain()
            if done:
                out.extend(done)
                self.speech_start_sample = None
                if self._vad.is_speech_detected():
                    self.speech_start_sample = max(0, self._consumed - self._lead)
        return out

    def flush(self) -> list[SpeechSegment]:
        if len(self._pending):
            pad = np.zeros(self._window - len(self._pending), dtype=np.float32)
            self._vad.accept_waveform(np.concatenate([self._pending, pad]))
            self._pending = np.zeros(0, dtype=np.float32)
        self._vad.flush()
        self.speech_start_sample = None
        return self._drain()

    def reset(self) -> None:
        self._vad.reset()
        self._pending = np.zeros(0, dtype=np.float32)
        self._consumed = 0
        self.speech_start_sample = None


class EnergyVAD:
    """RMS energy detector with hysteresis. Works on clean recordings only."""

    name = "energy"

    def __init__(self, settings: AudioSettings, frame_s: float = 0.03, threshold_db: float = -35.0):
        self.frame = int(frame_s * SAMPLE_RATE)
        self.threshold = 10 ** (threshold_db / 20)
        self.min_silence = int(settings.min_silence_s / frame_s)
        self.min_speech = int(settings.min_speech_s / frame_s)
        self.max_speech = int(settings.max_speech_s * SAMPLE_RATE)
        self._pending = np.zeros(0, dtype=np.float32)
        self._consumed = 0
        self._buf: list[np.ndarray] = []
        self._speech_frames = 0
        self._silence_frames = 0
        self.speech_start_sample: int | None = None

    @property
    def in_speech(self) -> bool:
        return self.speech_start_sample is not None and self._speech_frames >= self.min_speech

    def _close(self) -> list[SpeechSegment]:
        out = []
        if self.speech_start_sample is not None and self._speech_frames >= self.min_speech:
            audio = np.concatenate(self._buf)
            # trim trailing silence
            trim = self._silence_frames * self.frame
            if trim and trim < len(audio):
                audio = audio[:-trim]
            out.append(SpeechSegment(self.speech_start_sample, audio))
        self._buf, self._speech_frames, self._silence_frames = [], 0, 0
        self.speech_start_sample = None
        return out

    def accept(self, samples: np.ndarray) -> list[SpeechSegment]:
        self._pending = np.concatenate([self._pending, samples.astype(np.float32)])
        out: list[SpeechSegment] = []
        while len(self._pending) >= self.frame:
            f, self._pending = self._pending[: self.frame], self._pending[self.frame:]
            loud = float(np.sqrt(np.mean(f ** 2))) > self.threshold
            if self.speech_start_sample is None:
                if loud:
                    self.speech_start_sample = self._consumed
                    self._buf, self._speech_frames, self._silence_frames = [f], 1, 0
            else:
                self._buf.append(f)
                if loud:
                    self._speech_frames += 1
                    self._silence_frames = 0
                else:
                    self._silence_frames += 1
                    if self._silence_frames >= self.min_silence:
                        out.extend(self._close())
                if self.speech_start_sample is not None and sum(map(len, self._buf)) >= self.max_speech:
                    out.extend(self._close())
            self._consumed += self.frame
        return out

    def flush(self) -> list[SpeechSegment]:
        if len(self._pending):
            if self.speech_start_sample is not None:
                self._buf.append(self._pending)
            self._pending = np.zeros(0, dtype=np.float32)
        return self._close()

    def reset(self) -> None:
        self._pending = np.zeros(0, dtype=np.float32)
        self._consumed = 0
        self._buf, self._speech_frames, self._silence_frames = [], 0, 0
        self.speech_start_sample = None


def create_vad(settings: AudioSettings):
    """Silero when available, energy fallback otherwise."""
    if settings.backend != "mock" and settings.silero_vad.exists():
        try:
            return SileroVAD(settings)
        except Exception as exc:  # pragma: no cover - environment specific
            log.warning("Silero VAD failed to load (%s); using energy VAD", exc)
    elif settings.backend != "mock":
        log.warning("Silero VAD model not found at %s; using energy VAD", settings.silero_vad)
    return EnergyVAD(settings)


def split_segments(samples: np.ndarray, settings: AudioSettings | None = None) -> list[SpeechSegment]:
    """Convenience: run VAD over a whole clip."""
    vad = create_vad(settings or AudioSettings())
    segs = vad.accept(samples)
    segs += vad.flush()
    return segs
