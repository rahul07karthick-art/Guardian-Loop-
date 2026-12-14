# Models

Model files are not committed to Git (they are large). Download them once with:

```bash
python -m backend.audio.download_models --with-small
```

| Path | Used for | Size on disk |
|---|---|---|
| `silero_vad.onnx` | voice activity detection | 1 MB |
| `sherpa-onnx-whisper-base/` | default speech recognition and language ID | 430 MB |
| `sherpa-onnx-whisper-tiny/` | fallback for slow laptops | 245 MB |
| `sherpa-onnx-whisper-small/` | Hindi and Tamil turns (optional) | 1.3 GB |
| `speaker/3dspeaker_...16k.onnx` | speaker embeddings | 38 MB |
| `speaker/sherpa-onnx-pyannote-segmentation-3-0/` | batch diarization (experimental) | 7 MB |
| `tts/` | Piper voices, only to regenerate demo WAVs (`--with-tts`) | 250 MB |

All come from the sherpa-onnx GitHub releases. To share them on the hackathon network without internet, copy this folder by USB.
