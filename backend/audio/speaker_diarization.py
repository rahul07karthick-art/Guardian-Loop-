"""Speaker identification and diarization.

Streaming path (used by the live pipeline), per finished speech turn:
  1. Stereo source: compare channel energy. Call recordings often put each
     party on its own channel, which is the most reliable labelling.
  2. Otherwise speaker embeddings (3D-Speaker ERes2Net via sherpa-onnx):
     - if the elderly user's voice has been enrolled, a matching turn is
       ELDERLY_USER and any other voice is UNKNOWN_CALLER;
     - without enrollment, voices are clustered online and labelled by
       GS_FIRST_SPEAKER_ROLE (default: everything stays UNKNOWN).

Batch path (diarize_file): pyannote segmentation + embedding clustering for
a whole prerecorded file. Useful for checking demo recordings.

Labels always come from the contract's allowed values:
UNKNOWN_CALLER, ELDERLY_USER, GUARDIAN, UNKNOWN.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .settings import SAMPLE_RATE, SPEAKER_VALUES, AudioSettings

log = logging.getLogger(__name__)


def _unit(v: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(v))
    return v / n if n else v


@dataclass
class SpeakerResult:
    label: str
    score: float = 0.0
    cluster: int | None = None
    method: str = "none"


@dataclass
class _Cluster:
    centroid: np.ndarray
    label: str
    count: int = 1


@dataclass
class SpeakerIdentifier:
    settings: AudioSettings
    enrolled: dict[str, np.ndarray] = field(default_factory=dict)
    clusters: list[_Cluster] = field(default_factory=list)

    def __post_init__(self):
        self._extractor = None
        if self.settings.backend != "mock" and Path(self.settings.speaker_embedding).exists():
            try:
                import sherpa_onnx as so
                cfg = so.SpeakerEmbeddingExtractorConfig(
                    model=str(self.settings.speaker_embedding), num_threads=self.settings.num_threads)
                self._extractor = so.SpeakerEmbeddingExtractor(cfg)
            except Exception as exc:  # pragma: no cover
                log.warning("Speaker embedding model failed to load: %s", exc)
        elif self.settings.backend != "mock":
            log.warning("Speaker embedding model not found at %s", self.settings.speaker_embedding)

    @property
    def available(self) -> bool:
        return self._extractor is not None

    def embed(self, samples: np.ndarray) -> np.ndarray | None:
        if self._extractor is None or len(samples) < SAMPLE_RATE // 4:
            return None
        s = self._extractor.create_stream()
        s.accept_waveform(SAMPLE_RATE, samples.astype(np.float32))
        s.input_finished()
        if not self._extractor.is_ready(s):
            return None
        return _unit(np.array(self._extractor.compute(s), dtype=np.float32))

    def enroll(self, role: str, samples: np.ndarray) -> bool:
        """Register a known voice (ELDERLY_USER or GUARDIAN) from a few seconds of speech."""
        if role not in ("ELDERLY_USER", "GUARDIAN"):
            raise ValueError("Only ELDERLY_USER or GUARDIAN can be enrolled")
        emb = self.embed(samples)
        if emb is None:
            return False
        prev = self.enrolled.get(role)
        self.enrolled[role] = _unit(emb if prev is None else prev + emb)
        return True

    def reset_session(self) -> None:
        """Forget per-call clusters. Enrollments are kept (they belong to the device, not the call)."""
        self.clusters.clear()

    # ---- labelling ---------------------------------------------------------

    def _label_new_cluster(self) -> str:
        if self.enrolled:
            return "UNKNOWN_CALLER"  # a voice that is not an enrolled one
        first = self.settings.first_speaker_role
        if first not in ("ELDERLY_USER", "UNKNOWN_CALLER"):
            return "UNKNOWN"
        if not self.clusters:
            return first
        return "UNKNOWN_CALLER" if first == "ELDERLY_USER" else "ELDERLY_USER"

    def identify(self, samples: np.ndarray, channels: np.ndarray | None = None,
                 update: bool = True) -> SpeakerResult:
        """Label one turn. update=False (for partial updates) never changes the clusters."""
        if channels is not None and channels.shape[0] >= 2:
            res = self._by_channel(channels)
            if res is not None:
                return res
        emb = self.embed(samples)
        if emb is None:
            return SpeakerResult("UNKNOWN", method="none")

        thr = self.settings.speaker_threshold
        best_i, best = -1, -1.0
        for i, c in enumerate(self.clusters):
            sc = float(_unit(c.centroid) @ emb)
            if sc > best:
                best_i, best = i, sc

        if self.enrolled:
            role, score = max(((r, float(e @ emb)) for r, e in self.enrolled.items()), key=lambda t: t[1])
            # Short turns give weaker embeddings, so an enrolled voice wins when it is a
            # reasonable match AND a better match than every unknown voice heard so far.
            if score >= thr or (score >= thr * 0.6 and score > best):
                return SpeakerResult(role, round(score, 3), method="enrollment")
        if best >= thr:
            c = self.clusters[best_i]
            if update:
                c.centroid = c.centroid + emb
                c.count += 1
            return SpeakerResult(c.label, round(best, 3), best_i, "cluster")
        label = self._label_new_cluster()
        if not update:
            return SpeakerResult(label, round(max(best, 0.0), 3), None, "new_cluster")
        self.clusters.append(_Cluster(emb.copy(), label))
        return SpeakerResult(label, round(max(best, 0.0), 3), len(self.clusters) - 1, "new_cluster")

    def _by_channel(self, channels: np.ndarray) -> SpeakerResult | None:
        rms = np.sqrt(np.mean(channels[:2] ** 2, axis=1)) + 1e-9
        ratio = float(rms[0] / rms[1])
        if ratio > 2.0:
            return SpeakerResult(self.settings.stereo_left_role, round(ratio, 2), method="stereo")
        if ratio < 0.5:
            return SpeakerResult(self.settings.stereo_right_role, round(1 / ratio, 2), method="stereo")
        return None  # both channels active: fall back to embeddings


def diarize_file(samples: np.ndarray, settings: AudioSettings | None = None, num_speakers: int = 2):
    """Offline diarization of a whole clip. Returns [(start_s, end_s, speaker_index)]."""
    import sherpa_onnx as so

    s = settings or AudioSettings()
    cfg = so.OfflineSpeakerDiarizationConfig(
        segmentation=so.OfflineSpeakerSegmentationModelConfig(
            pyannote=so.OfflineSpeakerSegmentationPyannoteModelConfig(model=str(s.speaker_segmentation)),
            num_threads=s.num_threads,
        ),
        embedding=so.SpeakerEmbeddingExtractorConfig(model=str(s.speaker_embedding), num_threads=s.num_threads),
        clustering=so.FastClusteringConfig(num_clusters=num_speakers),
        min_duration_on=0.3,
        min_duration_off=0.5,
    )
    sd = so.OfflineSpeakerDiarization(cfg)
    result = sd.process(samples.astype(np.float32)).sort_by_start_time()
    return [(round(r.start, 2), round(r.end, 2), int(r.speaker)) for r in result]


assert set(SPEAKER_VALUES) == {"UNKNOWN_CALLER", "ELDERLY_USER", "GUARDIAN", "UNKNOWN"}
