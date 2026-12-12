import base64
import json
import os
from pathlib import Path
import secrets
import tempfile
import time
import unittest
from unittest.mock import patch
from datetime import datetime, timezone
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from backend.bridge import server
from backend.bridge.alert_crypto import decrypt_alert


def risk(session='demo-session', event_id='risk-one'):
    return dict(schema_version='1.0', event_type='risk_update', session_id=session, event_id=event_id, timestamp=datetime.now(timezone.utc).isoformat(), risk_score=80, risk_level='CRITICAL', alert_triggered=True, language='en', privacy_mode='redacted', triggered_signals=[], explanations=['Caller requested OTP 123456'], latest_turn=dict(speaker='UNKNOWN_CALLER', language='en', redacted_text='OTP 123456', is_final=True), recommended_action='Do not share your OTP.')


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = patch.object(server, 'DB_PATH', Path(self.temp.name) / 'test.db')
        self.db.start(); self.addCleanup(self.db.stop)
        self.env = patch.dict(os.environ, dict(PAIRING_CODE='test-enrollment-code', GUARDIAN_TOKEN='guardian-test-token', AI_TOKEN='ai-test-token', GUARDIAN_ALERT_KEY=base64.b64encode(secrets.token_bytes(32)).decode()))
        self.env.start(); self.addCleanup(self.env.stop)

    def start(self, client):
        pair = client.post('/api/v1/pair', json=dict(device_id='test-device', pairing_code='test-enrollment-code'))
        self.assertEqual(pair.status_code, 200)
        headers = {'Authorization': 'Bearer ' + pair.json()['device_token']}
        self.assertEqual(client.post('/api/v1/session/start', headers=headers, json={'session_id': 'demo-session'}).status_code, 200)
        return headers

    def test_audio_risk_encryption_ticket_and_ack(self):
        with TestClient(server.app) as client:
            headers = self.start(client)
            ticket = client.post('/api/v1/guardian/ws-ticket', headers={'Authorization': 'Bearer guardian-test-token'}).json()['ticket']
            with client.websocket_connect('/ws/ai', headers={'Authorization': 'Bearer ai-test-token'}) as ai, client.websocket_connect('/ws/elderly', headers=headers) as elderly, client.websocket_connect('/ws/guardian?ticket=' + ticket) as guardian:
                self.assertEqual(elderly.receive_json()['event_type'], 'connection_state')
                self.assertEqual(guardian.receive_json()['event_type'], 'guardian_ready')
                audio = dict(schema_version='1.0', event_type='audio_chunk', session_id='demo-session', timestamp=datetime.now(timezone.utc).isoformat(), sequence=1, encoding='pcm_s16le', channels=1, sample_rate=16000, audio_base64=base64.b64encode(b'\x00\x00' * 1600).decode())
                elderly.send_json(audio)
                self.assertEqual(ai.receive_json(), audio)
                ai.send_json(risk())
                envelope = guardian.receive_json()
                self.assertEqual(envelope['event_type'], 'encrypted_alert')
                self.assertNotIn('123456', json.dumps(envelope))
                self.assertNotIn('123456', json.dumps(decrypt_alert(envelope)))
                self.assertEqual(elderly.receive_json()['risk_score'], 80)
                guardian.send_json(dict(schema_version='1.0', event_type='guardian_command', command_id='ack-one', session_id='demo-session', action='ACKNOWLEDGE_ALERT', issued_by='guardian_001', timestamp=datetime.now(timezone.utc).isoformat()))
                self.assertEqual(elderly.receive_json()['action'], 'ACKNOWLEDGE_ALERT')
                with server.connect_db() as db:
                    self.assertEqual(db.execute('SELECT COUNT(*) FROM guardian_outbox').fetchone()[0], 0)
                    self.assertNotIn('123456', str(db.execute('SELECT payload FROM incidents').fetchall()))
                elderly.send_json(audio)
                self.assertEqual(elderly.receive_json()['event_type'], 'error')
            with self.assertRaises(WebSocketDisconnect):
                with client.websocket_connect('/ws/guardian?ticket=' + ticket):
                    pass

    def test_offline_alert_and_session_survive_restart(self):
        with TestClient(server.app) as client:
            headers = self.start(client)
            with client.websocket_connect('/ws/ai', headers={'Authorization': 'Bearer ai-test-token'}) as ai, client.websocket_connect('/ws/elderly', headers=headers) as elderly:
                elderly.receive_json()
                ai.send_json(risk())
                elderly.receive_json()
        with TestClient(server.app) as client:
            self.assertIn('demo-session', client.get('/api/v1/session/status', headers=headers).json()['sessions'])
            with client.websocket_connect('/ws/guardian', headers={'Authorization': 'Bearer guardian-test-token'}) as guardian:
                self.assertEqual(guardian.receive_json()['recovery_count'], 1)
                self.assertEqual(decrypt_alert(guardian.receive_json())['event_id'], 'risk-one')
            with server.connect_db() as db:
                db.execute('UPDATE guardian_outbox SET expires_at = ?', (time.time() - 1,))
            with client.websocket_connect('/ws/guardian', headers={'Authorization': 'Bearer guardian-test-token'}) as guardian:
                self.assertEqual(guardian.receive_json()['recovery_count'], 0)
            self.assertEqual(client.post('/api/v1/session/end', headers=headers, json={'session_id': 'demo-session'}).status_code, 200)
        with TestClient(server.app) as client:
            self.assertEqual(client.get('/api/v1/session/status', headers=headers).json()['sessions'], {})

    def test_expiry_survives_restart_and_bad_events_are_rejected(self):
        with TestClient(server.app) as client:
            with server.connect_db() as db:
                db.execute('UPDATE enrollment SET expires_at = ?', (time.time() - 1,))
        with TestClient(server.app) as client:
            self.assertEqual(client.post('/api/v1/pair', json=dict(device_id='test-device', pairing_code='test-enrollment-code')).status_code, 403)
            with client.websocket_connect('/ws/ai', headers={'Authorization': 'Bearer ai-test-token'}) as ai:
                ai.send_json({'schema_version': '1.0', 'event_type': []})
                self.assertEqual(ai.receive_json()['event_type'], 'error')
