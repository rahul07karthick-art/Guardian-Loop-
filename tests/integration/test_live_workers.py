"""Real loopback sockets and subprocesses, using only synthetic PCM and mock AI."""
import asyncio
import base64
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import secrets
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from websockets.asyncio.client import connect
from backend.bridge.guardian_cli import issue_qr, send_command
from backend.bridge.ai_worker import send_adapter_results
from backend.bridge.private_files import is_private_file


class RecordingSocket:
    def __init__(self): self.messages = []
    async def send(self, message): self.messages.append(json.loads(message))


class LiveWorkerTests(unittest.TestCase):
    def test_adapter_can_return_transcript_and_risk_events_together(self):
        socket = RecordingSocket()
        transcript_event = {'event_type': 'transcript', 'text': 'Caller speech'}
        risk_event = {'event_type': 'risk_update', 'risk_score': 60}
        asyncio.run(send_adapter_results(socket, transcript_event))
        asyncio.run(send_adapter_results(socket, [transcript_event, risk_event]))
        asyncio.run(send_adapter_results(socket, None))
        self.assertEqual(socket.messages, [transcript_event, transcript_event, risk_event])

    def test_capture_transport_to_mock_warning_and_guardian_ack(self):
        with tempfile.TemporaryDirectory() as directory:
            with socket.socket() as probe:
                probe.bind(('127.0.0.1', 0)); port = probe.getsockname()[1]
            url = f'http://127.0.0.1:{port}'
            ws_url = f'ws://127.0.0.1:{port}'
            database = str(Path(directory) / 'bridge.db')
            env = dict(os.environ, DATABASE_PATH=database, PAIRING_CODE=secrets.token_urlsafe(32), AI_TOKEN=secrets.token_urlsafe(32), GUARDIAN_TOKEN=secrets.token_urlsafe(32), GUARDIAN_ALERT_KEY=base64.b64encode(secrets.token_bytes(32)).decode())
            processes = []
            def spawn(*args):
                process = subprocess.Popen([sys.executable, '-m', *args], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                processes.append(process)
            def http(path, body=None, token=None):
                headers = {'Content-Type': 'application/json'}
                if token: headers['Authorization'] = 'Bearer ' + token
                request = urllib.request.Request(url + path, headers=headers, data=json.dumps(body).encode() if body is not None else None)
                with urllib.request.urlopen(request, timeout=2) as response: return json.load(response)
            def wait_for(condition):
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline:
                    try:
                        if condition(): return
                    except (OSError, sqlite3.Error): pass
                    time.sleep(.05)
                self.fail('Local worker condition did not complete')
            try:
                spawn('backend.bridge.run', '--trusted-local-demo', '--port', str(port))
                wait_for(lambda: http('/health')['status'] == 'ok')
                token = http('/api/v1/pair', {'device_id': 'live-test-phone', 'pairing_code': env['PAIRING_CODE']})['device_token']
                http('/api/v1/session/start', {'session_id': 'live-test-session'}, token)
                spawn('backend.bridge.ai_worker', '--mock', '--url', ws_url)
                spawn('backend.bridge.guardian_receiver', '--url', ws_url, '--ledger', str(Path(directory) / 'receiver.db'))
                wait_for(lambda: all(http('/api/v1/session/status', token=token)[field] for field in ('ai_connected', 'guardian_connected')))
                async def send_audio():
                    async with connect(ws_url + '/ws/elderly', additional_headers={'Authorization': 'Bearer ' + token}, proxy=None) as elderly:
                        await elderly.recv()
                        await elderly.send(json.dumps(dict(schema_version='1.0', event_type='audio_chunk', session_id='live-test-session', sequence=1, timestamp=datetime.now(timezone.utc).isoformat(), encoding='pcm_s16le', sample_rate=16000, channels=1, audio_base64=base64.b64encode(bytes(3200)).decode())))
                        while True:
                            event = json.loads(await asyncio.wait_for(elderly.recv(), 5))
                            if event['event_type'] == 'risk_update':
                                self.assertIn('MOCK DEMO', event['recommended_action'])
                                return
                asyncio.run(send_audio())
                guardian_env = Path(directory) / 'guardian.env'
                guardian_env.write_text(f"GUARDIAN_TOKEN={env['GUARDIAN_TOKEN']}\nGUARDIAN_ID=guardian_001\n")
                guardian_env.chmod(0o600)
                enrollment_qr = Path(directory) / 'enrollment.svg'
                settings_qr = Path(directory) / 'settings.svg'
                issue_qr(url, env['GUARDIAN_TOKEN'], '/api/v1/guardian/enrollment', 'guardian_pairing', enrollment_qr)
                issue_qr(url, env['GUARDIAN_TOKEN'], '/api/v1/guardian/settings-unlock', 'guardian_settings_unlock', settings_qr)
                self.assertTrue(is_private_file(enrollment_qr))
                self.assertTrue(is_private_file(settings_qr))
                result = asyncio.run(send_command(url, env['GUARDIAN_TOKEN'], 'guardian_001', 'REQUEST_STATUS', None, 'command-status'))
                self.assertEqual(result['outcome'], 'status')
                self.assertTrue(result['session_active'])
                self.assertFalse(result['device_connected'])
                self.assertNotIn('microphone_active', result)
                def acknowledged():
                    db = sqlite3.connect(database)
                    try:
                        return db.execute('SELECT COUNT(*) FROM incidents').fetchone()[0] == 1 and db.execute('SELECT COUNT(*) FROM guardian_outbox').fetchone()[0] == 0
                    finally:
                        db.close()
                wait_for(acknowledged)
            finally:
                for process in reversed(processes):
                    process.terminate()
                    try: process.wait(timeout=5)
                    except subprocess.TimeoutExpired: process.kill(); process.wait()
