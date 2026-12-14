"""Member 1 speech adapter running inside Member 3's real bridge and AI worker.

Path exercised (all real processes over loopback):
  elderly socket --audio_chunk--> bridge --> ai_worker --adapter backend.audio.adapter:handle
  --> transcript events --> bridge --> elderly socket (live captions)
  and final transcripts --> intelligence hook --> risk_update --> bridge --> elderly + guardian outbox

The mock run needs no models and always runs. The real run uses Whisper and is
skipped when the models are not downloaded.
"""

import asyncio
import base64
from contextlib import closing
import json
import os
import secrets
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from websockets.asyncio.client import connect

from audio_test_helpers import NO_MODELS_REASON, ROOT, SAMPLES, load_script, speech_available


def stream_wav_through_bridge(test, name, extra_env, expect_finals, timeout_s, need_risk=True,
                              intelligence_adapter="fake_intelligence:handle"):
    from backend.audio.capture import float_to_pcm16_bytes, load_wav

    pcm = float_to_pcm16_bytes(load_wav(SAMPLES / f"{name}.wav").samples)
    with tempfile.TemporaryDirectory() as directory:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        url, ws_url = f"http://127.0.0.1:{port}", f"ws://127.0.0.1:{port}"
        database = str(Path(directory) / "bridge.db")
        env = dict(os.environ, DATABASE_PATH=database, PAIRING_CODE=secrets.token_urlsafe(32),
                   AI_TOKEN=secrets.token_urlsafe(32), GUARDIAN_TOKEN=secrets.token_urlsafe(32),
                   GUARDIAN_ALERT_KEY=base64.b64encode(secrets.token_bytes(32)).decode(),
                   PYTHONPATH=os.pathsep.join([str(ROOT), str(ROOT / "tests" / "audio")]),
                   GS_INTELLIGENCE_ADAPTER=intelligence_adapter, **extra_env)
        processes = []

        def spawn(*args):
            processes.append(subprocess.Popen([sys.executable, "-m", *args], env=env, cwd=ROOT,
                                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))

        def http(path, body=None, token=None):
            headers = {"Content-Type": "application/json"}
            if token:
                headers["Authorization"] = "Bearer " + token
            req = urllib.request.Request(url + path, headers=headers,
                                         data=json.dumps(body).encode() if body is not None else None)
            with urllib.request.urlopen(req, timeout=2) as r:
                return json.load(r)

        def wait_for(cond, limit=30):
            deadline = time.monotonic() + limit
            while time.monotonic() < deadline:
                try:
                    if cond():
                        return
                except OSError:
                    pass
                time.sleep(0.1)
            test.fail("bridge/worker did not become ready")

        try:
            spawn("backend.bridge.run", "--trusted-local-demo", "--port", str(port))
            wait_for(lambda: http("/health")["status"] == "ok")
            token = http("/api/v1/pair", {"device_id": "audio-test-phone", "pairing_code": env["PAIRING_CODE"]})["device_token"]
            session_id = "audio-test-session"
            http("/api/v1/session/start", {"session_id": session_id}, token)
            spawn("backend.bridge.ai_worker", "--adapter", "backend.audio.adapter:handle", "--url", ws_url)
            wait_for(lambda: http("/api/v1/session/status", token=token)["ai_connected"])

            async def run():
                received = []
                async with connect(ws_url + "/ws/elderly", additional_headers={"Authorization": "Bearer " + token},
                                   proxy=None) as phone:
                    await phone.recv()  # connection_state
                    step = 3200  # 100 ms, as Android sends
                    for seq, i in enumerate(range(0, len(pcm), step), start=1):
                        await phone.send(json.dumps(dict(
                            schema_version="1.0", event_type="audio_chunk", session_id=session_id, sequence=seq,
                            timestamp=datetime.now(timezone.utc).isoformat(), encoding="pcm_s16le",
                            sample_rate=16000, channels=1,
                            audio_base64=base64.b64encode(pcm[i:i + step]).decode())))
                    # 2 s of silence so the last turn is closed by the VAD
                    for k in range(20):
                        await phone.send(json.dumps(dict(
                            schema_version="1.0", event_type="audio_chunk", session_id=session_id, sequence=seq + 1 + k,
                            timestamp=datetime.now(timezone.utc).isoformat(), encoding="pcm_s16le",
                            sample_rate=16000, channels=1, audio_base64=base64.b64encode(bytes(step)).decode())))
                    deadline = time.monotonic() + timeout_s
                    while time.monotonic() < deadline:
                        try:
                            msg = json.loads(await asyncio.wait_for(phone.recv(), 2))
                        except asyncio.TimeoutError:
                            continue
                        test.assertNotEqual(msg.get("event_type"), "error", "bridge rejected an event")
                        received.append(msg)
                        finals = [m for m in received if m.get("event_type") == "transcript" and m["is_final"]]
                        has_risk = any(m["event_type"] == "risk_update" for m in received)
                        if len(finals) >= expect_finals and (has_risk or not need_risk):
                            break
                return received

            received = asyncio.run(run())
            with closing(sqlite3.connect(database)) as db:
                incidents = db.execute("SELECT COUNT(*) FROM incidents").fetchone()[0]
            return received, incidents
        finally:
            for p in reversed(processes):
                p.terminate()
                try:
                    p.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait()


class BridgeIntegrationMockTests(unittest.TestCase):
    def test_mock_speech_through_real_bridge(self):
        script = load_script("scam_otp_en")
        received, incidents = stream_wav_through_bridge(
            self, "scam_otp_en",
            {"GS_AUDIO_BACKEND": "mock", "GS_MOCK_SCRIPT": str(SAMPLES / "scam_otp_en.script.json")},
            expect_finals=len(script["turns"]), timeout_s=30)
        transcripts = [m for m in received if m["event_type"] == "transcript"]
        finals = [m for m in transcripts if m["is_final"]]
        self.assertEqual([f["text"] for f in finals], [t["text"] for t in script["turns"]])
        self.assertEqual([m["sequence"] for m in transcripts], sorted(m["sequence"] for m in transcripts))
        self.assertTrue(all(m.get("source") == "MICROPHONE" for m in transcripts))
        risks = [m for m in received if m["event_type"] == "risk_update"]
        self.assertTrue(risks and "TEST FIXTURE" in risks[0]["recommended_action"])
        self.assertGreaterEqual(incidents, 1)

    def test_mock_speech_integrates_with_member2_intelligence(self):
        script = load_script("scam_otp_en")
        received, incidents = stream_wav_through_bridge(
            self, "scam_otp_en",
            {"GS_AUDIO_BACKEND": "mock", "GS_MOCK_SCRIPT": str(SAMPLES / "scam_otp_en.script.json")},
            expect_finals=len(script["turns"]), timeout_s=30,
            intelligence_adapter="backend.intelligence.adapter:handle")
        risks = [message for message in received if message.get("event_type") == "risk_update"]
        self.assertTrue(risks)
        self.assertTrue(any(item["signal"] == "OTP_SOLICITATION"
                            for risk in risks for item in risk["triggered_signals"]))
        self.assertTrue(any(risk.get("alert_priority") == "URGENT" for risk in risks))
        self.assertGreaterEqual(incidents, 1)


@unittest.skipUnless(speech_available(), NO_MODELS_REASON)
class BridgeIntegrationRealModelTests(unittest.TestCase):
    def test_real_speech_through_real_bridge(self):
        script = load_script("scam_otp_en")
        received, _ = stream_wav_through_bridge(
            self, "scam_otp_en",
            {"GS_ELDERLY_ENROLLMENT_WAV": str(SAMPLES / "elderly_enrollment.wav"), "GS_AUDIO_PARTIALS": "1"},
            expect_finals=len(script["turns"]), timeout_s=120, need_risk=False)
        finals = [m for m in received if m["event_type"] == "transcript" and m["is_final"]]
        self.assertEqual(len(finals), len(script["turns"]))
        self.assertEqual([f["speaker"] for f in finals], [t["speaker"] for t in script["turns"]])
        text = " ".join(f["text"].lower() for f in finals)
        for word in ("bank", "blocked", "urgent", "son"):
            self.assertIn(word, text)


if __name__ == "__main__":
    unittest.main()
