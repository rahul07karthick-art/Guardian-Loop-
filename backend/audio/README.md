# Module A: Speech Intelligence (Member 1)

Branch `feature/audio`. Owns `backend/audio/`, `tests/audio/` and the model downloads in `models/`.

Turns 16 kHz phone audio into speaker-labelled transcript events that follow the shared `contracts/transcript_event.schema.json`. It runs fully offline once the models are downloaded. Audio and transcript text stay in memory and are never logged or written to disk.

```
phone mic (speakerphone call scan) --audio_chunk--> bridge --> ai_worker --adapter backend.audio.adapter:handle
   VAD -> language ID -> Whisper -> speaker label -> transcript (source MICROPHONE)
   --> bridge --> phone (live captions)
   final transcripts --> Member 2's adapter (GS_INTELLIGENCE_ADAPTER) --> risk_update --> bridge
```

## Setup on the speech laptop (Laptop 1)

From the repo root, with Python 3.12:

```bash
python -m venv backend/.venv
backend/.venv/bin/python -m pip install -r backend/requirements-dev.txt -r backend/audio/requirements.txt
backend/.venv/bin/python -m backend.audio.download_models --with-small --with-turbo   # once, needs internet, ~3 GB
backend/.venv/bin/python -m unittest discover -s tests/audio -v            # 35 tests, about 1 to 2 minutes
```

On Windows use `backend\.venv\Scripts\python` in place of `backend/.venv/bin/python`.

If a laptop's security policy blocks the speech engine (`DLL load failed ... Application Control policy`), the real-model tests are skipped. Use a different laptop for speech.

## Run with the bridge (the real demo path)

1. Member 3 starts the bridge on Laptop 2 as in `docs/setup.md`.
2. On Laptop 1, load the same `.env` (it holds `AI_TOKEN`), then run:

```bash
export GS_ELDERLY_ENROLLMENT_WAV=backend/audio/samples/elderly_enrollment.wav   # replace with the real user's voice
export GS_INTELLIGENCE_ADAPTER=backend.intelligence.adapter:handle               # once Member 2 has it
backend/.venv/bin/python -m backend.bridge.ai_worker --adapter backend.audio.adapter:handle --url ws://<laptop2-ip>:8000
```

It prints `Speech adapter ready` after about 5 seconds.
3. On the phone, start a session and tap Record (or start a call scan on speakerphone). Captions appear on the phone as people speak.

To demo with the prerecorded WAVs, play them from a laptop speaker next to the phone while it records.

## Run without the bridge

```bash
# transcript events for a demo file
python -m backend.audio.demo_player backend/audio/samples/scam_otp_en.wav \
    --enroll-elderly backend/audio/samples/elderly_enrollment.wav --out /tmp/otp.jsonl

# no models at all: replay a scripted call (for teammates)
python -m backend.audio.demo_player --script backend/audio/samples/scam_otp_en.script.json --realtime
```

## For Member 2: how to receive transcripts

Write a function and point `GS_INTELLIGENCE_ADAPTER` at it as `module:function`. It may be sync or async. It receives:

- every final transcript from the microphone (`is_final: true`, `source: MICROPHONE`);
- every transcript the phone sends itself (`source: SAMSUNG_CAPTIONS`);
- `{"event_type": "session_ended", "session_id": ...}` when the session ends, after the last turn has been flushed to you. Clear your session state here.

Return a `risk_update` event, a list of them, or `None`. They are sent to the bridge together with the transcripts. Partial updates are never passed to you, so nothing is counted twice. `tests/audio/fake_intelligence.py` shows the shape. It is a test fixture, not detection.

Files to build against now: `backend/audio/samples/expected/*.jsonl` (real outputs from the demo WAVs) and `samples/*.script.json` (what was actually said).

## Transcript event rules

- `sequence` goes up by 1 for every event sent in a session, partial or final. The bridge rejects anything else.
- While a turn is being spoken, partial updates (`is_final: false`) are sent about every 2 seconds, only when the text changed.
- Each turn ends with exactly 1 final. The final replaces all partials sent since the previous final. Count finals only.
- `timestamp` is the UTC time the turn started; a turn's partials and final share it.
- `confidence` is a heuristic quality score, not a probability.
- `language` is `en`, `hi`, `ta` (or another code), `mixed` for code-switched turns, or `unknown`.
- Hindi and Tamil turns get no partials by default (`GS_INDIC_PARTIALS=1` to enable).
- `source` is `MICROPHONE` for audio from the bridge; `demo_player` leaves it out.

## Required Python interfaces (from the spec)

```python
import backend.audio as audio
audio.load_speech_model("en")
audio.process_audio_chunk(pcm_bytes, session_id="s1")   # -> list of transcript events
audio.detect_language(pcm_bytes)
audio.identify_speaker(pcm_bytes)
audio.transcribe(pcm_bytes)                              # -> {"text", "language", "confidence"}
audio.end_session()
```

Audio is 16 kHz mono signed 16-bit little-endian PCM bytes, the same as `audio_chunk`, or a float32 numpy array.

## Speaker labels

On a speakerphone call both voices reach one microphone, so labels come from voices:

- With `GS_ELDERLY_ENROLLMENT_WAV` (5 to 10 s of the elderly user speaking), matching turns are `ELDERLY_USER` and every other voice is `UNKNOWN_CALLER`. This is the recommended setup.
- Without it, voices are clustered and labelled `UNKNOWN`, unless `GS_FIRST_SPEAKER_ROLE` names the first voice heard.
- Stereo WAV files use their channels: left caller, right elderly.

The voice sample is read at startup and kept in memory only.

## Tested results (2 CPU cores, no GPU)

| Demo file | Turns | Speakers | Notes |
|---|---|---|---|
| scam_otp_en.wav | 8/8 | 8/8 | "OTP" misheard in the synthetic voice |
| scam_otp_en_stereo.wav | 8/8 | 8/8 | |
| scam_remote_access_en.wav | 6/6 | 6/6 | |
| normal_family_en.wav | 6/6 | 6/6 | |
| scam_otp_hi.wav | 6/6 | 6/6 | Devanagari, fewer misspellings with turbo than small |
| real Tamil call (96 s, not in repo) | 29 turns | not checked | turbo keeps "CVV", "OTP", account blocked, debit, transaction limit, spoken digits; Tamil spelling still rough |

The real-model run through the actual bridge and AI worker passes as well (`tests/audio/test_bridge_integration.py`). Processing a 30 s English call takes about 5 s (8.5 s with partials). With turbo, Hindi took about 32 s per 30 s here and Tamil 59 s per 96 s, so check speed on Laptop 1; set `GS_WHISPER_PREFIX_INDIC=small` if it falls behind.

## Known limits

- The demo WAVs are synthetic voices. They make Whisper hear "OTP" as "OT" or "old here" and "KYC" as "KSA". Record a real role-play before the final demo.
- Member 2 should match spoken variants: "one time password", "O T P", "OT", and in Hindi "ओटीपी" and "अटी पी". Spoken digits come out as numerals ("458291"), ready for redaction.
- Tamil works on a real call but the Tamil spelling is rough; scam words and digits come through. Whisper sometimes outputs another script (Greek, Japanese) on unclear audio; those turns are dropped.
- Romanised Hindi or Tamil is reported as `en`.
- Speakerphone audio picked up by the phone mic will be noisier than the demo files. Test it on the S24.
- `diarize_file()` (batch pyannote) mislabelled the demo files and is not used by the live path.

## Files

| File | Purpose |
|---|---|
| `adapter.py` | entry point for `ai_worker --adapter`; hands finals to Member 2 |
| `audio_streamer.py` | `SpeechEngine` (models) and `AudioSession` (one call): chunks in, events out |
| `capture.py` | WAV loading, resampling, normalization, PCM16 conversion, optional laptop mic |
| `vad.py` | Silero VAD, energy fallback |
| `speech_recognizer.py` | Whisper, per-language model choice, mock recognizer |
| `language_detector.py` | spoken language ID plus script detection |
| `speaker_diarization.py` | enrollment, clustering and stereo labels |
| `events.py` | builds and validates transcript events |
| `demo_player.py` | plays a WAV or script to stdout, JSONL or the AI socket |
| `download_models.py` | downloads all models into `models/` |
| `settings.py` | all settings, overridable with `GS_*` environment variables |
| `tools/make_demo_wavs.py` | regenerates the synthetic demo WAVs (needs `piper-tts`) |
| `samples/` | demo WAVs, ground-truth scripts, recorded outputs |

## Main settings

| Variable | Default | Meaning |
|---|---|---|
| `GS_AUDIO_BACKEND` | `sherpa` | `mock` runs with no models (`GS_MOCK_SCRIPT` gives the lines) |
| `GS_WHISPER_PREFIX` | `base` | `tiny` for a slow laptop, `small` for accuracy |
| `GS_WHISPER_PREFIX_INDIC` | `turbo,small` | models tried in order for Hindi and Tamil turns |
| `GS_LID_MIN_SECONDS` | `2.0` | shorter turns keep the previous turn's language |
| `GS_LANGUAGE` | `auto` | force `en`, `hi` or `ta` |
| `GS_AUDIO_PARTIALS` | `1` | partial captions through the adapter |
| `GS_VAD_MIN_SILENCE` | `0.5` | seconds of silence that end a turn |
| `GS_SPEAKER_THRESHOLD` | `0.5` | voice match threshold |
| `GS_NUM_THREADS` | `2` | CPU threads per model |

## Shared files this branch does not change

To stay inside Member 1's folders, these are left for the owners to update when merging:

- `backend/requirements*.txt`: optionally add `-r audio/requirements.txt` to the dev file.
- `docs/setup.md` and `docs/API.md`: add the `ai_worker --adapter backend.audio.adapter:handle` command and the sequence rule above.
- `docs/changelog.md`: Member 1 entry.
