"""Play a prerecorded WAV through the speech pipeline and emit transcript events.

This is the reliable demo input. Examples (run from the repo root):

    # print events as JSON lines
    python -m backend.audio.demo_player backend/audio/samples/scam_otp_en.wav

    # play at real speed, enroll the elderly user's voice, save events
    python -m backend.audio.demo_player backend/audio/samples/scam_otp_en.wav \
        --realtime --enroll-elderly backend/audio/samples/elderly_enrollment.wav \
        --out /tmp/events.jsonl

    # send transcripts straight to the bridge's AI socket (needs AI_TOKEN in the
    # environment and --session-id set to the session the phone has started)
    python -m backend.audio.demo_player backend/audio/samples/scam_otp_en.wav \
        --realtime --ws ws://192.168.1.101:8000/ws/ai --session-id <active-session-id>

    # no models at all: replay a scripted conversation
    python -m backend.audio.demo_player --script backend/audio/samples/scam_otp_en.script.json --realtime
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from .audio_streamer import AudioSession, SpeechEngine
from .capture import iter_chunks, load_wav
from .events import make_transcript_event, validate_transcript_event
from .settings import AudioSettings

log = logging.getLogger("demo_player")


class Sink:
    """Writes events to stdout, a JSONL file and/or a WebSocket."""

    def __init__(self, out: str | None, ws_url: str | None, quiet: bool, token: str | None):
        self.file = open(out, "w", encoding="utf-8") if out else None
        self.quiet = quiet
        self.ws = None
        if ws_url:
            from websockets.sync.client import connect
            headers = {"Authorization": f"Bearer {token}"} if token else None
            self.ws = connect(ws_url, additional_headers=headers, open_timeout=5)
            log.info("Connected to %s", ws_url)

    def __call__(self, event: dict):
        line = json.dumps(event, ensure_ascii=False)
        if not self.quiet:
            print(line, flush=True)
        if self.file:
            self.file.write(line + "\n")
            self.file.flush()
        if self.ws:
            self.ws.send(line)

    def close(self):
        if self.file:
            self.file.close()
        if self.ws:
            self.ws.close()


def play_script(script_path: str, session_id: str, sink: Sink, realtime: bool):
    """Model-free replay of a scripted conversation (for teammates without models)."""
    script = json.loads(Path(script_path).read_text(encoding="utf-8"))
    start = datetime.now(timezone.utc)
    t0 = time.monotonic()
    for seq, turn in enumerate(script["turns"], start=1):
        at = float(turn.get("start_s", seq * 4.0))
        if realtime:
            time.sleep(max(0.0, at - (time.monotonic() - t0)))
        ev = make_transcript_event(session_id=session_id, sequence=seq, session_start=start, offset_s=at,
                                   speaker=turn["speaker"], language=turn.get("language", "en"),
                                   text=turn["text"], confidence=0.9, is_final=True)
        validate_transcript_event(ev)
        sink(ev)


def play_wav(wav: str, session_id: str, sink: Sink, realtime: bool, chunk_s: float,
             enroll_elderly: str | None, settings: AudioSettings, partials: bool) -> dict:
    t_load = time.perf_counter()
    engine = SpeechEngine(settings)
    log.info("Models loaded in %.1fs: %s", time.perf_counter() - t_load, engine.describe())
    if enroll_elderly:
        ok = engine.speakers.enroll("ELDERLY_USER", load_wav(enroll_elderly).samples)
        log.info("Elderly voice enrollment: %s", "ok" if ok else "failed")
    clip = load_wav(wav)
    log.info("Playing %s (%.1fs, %s)", wav, clip.duration_s, "stereo" if clip.channels is not None else "mono")
    session = AudioSession(engine, session_id, on_event=sink, emit_partials=partials)
    step = int(chunk_s * clip.sample_rate)
    t0 = time.monotonic()
    for i, chunk in enumerate(iter_chunks(clip.samples, chunk_s)):
        ch = clip.channels[:, i * step:(i + 1) * step] if clip.channels is not None else None
        session.process_chunk(chunk, ch)
        if realtime:
            time.sleep(max(0.0, (i + 1) * chunk_s - (time.monotonic() - t0)))
    session.close()
    stats = dict(session.stats)
    stats["wall_seconds"] = round(time.monotonic() - t0, 2)
    stats["asr_seconds"] = round(stats["asr_seconds"], 2)
    return stats


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Guardian Shield AI speech demo player")
    ap.add_argument("wav", nargs="?", help="WAV file to play")
    ap.add_argument("--script", help="replay a .script.json without audio or models")
    ap.add_argument("--session-id", default="session_001")
    ap.add_argument("--realtime", action="store_true", help="pace playback at real speed")
    ap.add_argument("--chunk", type=float, default=0.1, help="chunk size in seconds (default 0.1)")
    ap.add_argument("--enroll-elderly", help="WAV of the elderly user's voice for speaker labelling")
    ap.add_argument("--language", help="en, ta, hi or auto (default from GS_LANGUAGE, else auto)")
    ap.add_argument("--no-partials", action="store_true", help="emit final events only")
    ap.add_argument("--out", help="also write events to this JSONL file")
    ap.add_argument("--ws", help="send events to this WebSocket URL (Member 3 bridge /ws/ai)")
    ap.add_argument("--token", default=os.environ.get("AI_TOKEN"),
                    help="bridge AI bearer token (default: AI_TOKEN from the environment)")
    ap.add_argument("--quiet", action="store_true", help="do not print events")
    args = ap.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s", stream=sys.stderr)
    if not args.wav and not args.script:
        ap.error("give a WAV file or --script")
    settings = AudioSettings()
    if args.language:
        settings.language = args.language

    sink = Sink(args.out, args.ws, args.quiet, args.token)
    try:
        if args.script and not args.wav:
            play_script(args.script, args.session_id, sink, args.realtime)
        else:
            stats = play_wav(args.wav, args.session_id, sink, args.realtime, args.chunk,
                             args.enroll_elderly, settings, not args.no_partials)
            log.info("Done: %s", stats)
    finally:
        sink.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
