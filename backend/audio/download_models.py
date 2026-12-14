"""Download the offline speech models into models/ (run once, needs internet).

    python -m backend.audio.download_models            # required set (~700 MB on disk)
    python -m backend.audio.download_models --with-small   # + Whisper small for Hindi/Tamil (~1.3 GB more)
    python -m backend.audio.download_models --with-turbo   # + Whisper turbo, clearest Tamil (~1 GB more)
    python -m backend.audio.download_models --with-tts     # + Piper voices to regenerate demo WAVs

After this, the speech module runs with no internet connection.
All models come from the sherpa-onnx GitHub releases.
"""

from __future__ import annotations

import argparse
import shutil
import tarfile
import tempfile
import urllib.request
from pathlib import Path

from .settings import REPO_ROOT

REL = "https://github.com/k2-fsa/sherpa-onnx/releases/download"
MODELS = REPO_ROOT / "models"

REQUIRED = [
    # (url, destination relative to models/, is_archive)
    (f"{REL}/asr-models/silero_vad.onnx", "silero_vad.onnx", False),
    (f"{REL}/asr-models/sherpa-onnx-whisper-base.tar.bz2", "sherpa-onnx-whisper-base", True),
    (f"{REL}/asr-models/sherpa-onnx-whisper-tiny.tar.bz2", "sherpa-onnx-whisper-tiny", True),
    (f"{REL}/speaker-recongition-models/3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx",
     "speaker/3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx", False),
    (f"{REL}/speaker-segmentation-models/sherpa-onnx-pyannote-segmentation-3-0.tar.bz2",
     "speaker/sherpa-onnx-pyannote-segmentation-3-0", True),
]
SMALL = [(f"{REL}/asr-models/sherpa-onnx-whisper-small.tar.bz2", "sherpa-onnx-whisper-small", True)]
TURBO = [(f"{REL}/asr-models/sherpa-onnx-whisper-turbo.tar.bz2", "sherpa-onnx-whisper-turbo", True)]
TTS = [
    (f"{REL}/tts-models/vits-piper-en_US-libritts_r-medium.tar.bz2", "tts/vits-piper-en_US-libritts_r-medium", True),
    (f"{REL}/tts-models/vits-piper-hi_IN-pratham-medium.tar.bz2", "tts/vits-piper-hi_IN-pratham-medium", True),
    (f"{REL}/tts-models/vits-piper-hi_IN-priyamvada-medium.tar.bz2", "tts/vits-piper-hi_IN-priyamvada-medium", True),
]


def fetch(url: str, dest: Path, archive: bool) -> None:
    if dest.exists():
        print(f"ok      {dest.relative_to(REPO_ROOT)}")
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    print(f"get     {url}")
    with tempfile.TemporaryDirectory() as tmp:
        tmpfile = Path(tmp) / "download"
        with urllib.request.urlopen(url) as r, open(tmpfile, "wb") as f:
            shutil.copyfileobj(r, f)
        if not archive:
            shutil.move(tmpfile, dest)
        else:
            with tarfile.open(tmpfile, "r:bz2") as t:
                t.extractall(Path(tmp) / "x", filter="data")
            (inner,) = list((Path(tmp) / "x").iterdir())
            shutil.move(inner, dest)
    print(f"saved   {dest.relative_to(REPO_ROOT)}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--with-small", action="store_true", help="Whisper small (recommended for Hindi/Tamil)")
    ap.add_argument("--with-turbo", action="store_true", help="Whisper turbo (~1 GB): clearest Tamil, used first if present")
    ap.add_argument("--with-tts", action="store_true", help="Piper voices for make_demo_wavs")
    a = ap.parse_args(argv)
    items = REQUIRED + (SMALL if a.with_small else []) + (TURBO if a.with_turbo else []) + (TTS if a.with_tts else [])
    for url, rel, archive in items:
        fetch(url, MODELS / rel, archive)
    print("Done. The speech module can now run offline.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
