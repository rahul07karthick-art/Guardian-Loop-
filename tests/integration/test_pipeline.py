import base64
import hashlib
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
from jsonschema import ValidationError
from backend.bridge import server
from backend.bridge.alert_crypto import decrypt_alert


def risk(session='demo-session', event_id='risk-one'):
    return dict(schema_version='1.0', event_type='risk_update', session_id=session, event_id=event_id, timestamp=datetime.now(timezone.utc).isoformat(), risk_score=80, risk_level='CRITICAL', alert_triggered=True, language='en', privacy_mode='redacted', triggered_signals=[], explanations=['Caller requested OTP 123456'], latest_turn=dict(speaker='UNKNOWN_CALLER', language='en', redacted_text='OTP 123456', is_final=True), recommended_action='Do not share your OTP.')


def transcript(session='demo-session', sequence=1):
    return dict(schema_version='1.0', event_type='transcript', session_id=session, sequence=sequence,
        timestamp=datetime.now(timezone.utc).isoformat(), speaker='UNKNOWN_CALLER', language='en',
        text='Please share your one-time code.', confidence=0.9, is_final=True)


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
                self.assertEqual(guardian.receive_json()['outcome'], 'acknowledged')
                with server.connect_db() as db:
                    self.assertEqual(db.execute('SELECT COUNT(*) FROM guardian_outbox').fetchone()[0], 0)
                    self.assertNotIn('123456', str(db.execute('SELECT payload FROM incidents').fetchall()))
                ai.send_json(risk(event_id='risk-two'))
                elderly.receive_json()
                with server.connect_db() as db:
                    self.assertEqual(db.execute('SELECT COUNT(*) FROM guardian_outbox').fetchone()[0], 0)
                guardian.send_json(dict(schema_version='1.0', event_type='guardian_command', command_id='ack-one', session_id='demo-session', action='ACKNOWLEDGE_ALERT', issued_by='guardian_001', timestamp=datetime.now(timezone.utc).isoformat()))
                self.assertEqual(guardian.receive_json()['event_type'], 'error')
                elderly.send_json(audio)
                self.assertEqual(elderly.receive_json()['event_type'], 'error')
            with self.assertRaises(WebSocketDisconnect):
                with client.websocket_connect('/ws/guardian?ticket=' + ticket):
                    pass

    def test_ai_transcript_is_validated_and_routed_only_to_the_elderly_session(self):
        with TestClient(server.app) as client:
            headers = self.start(client)
            with client.websocket_connect('/ws/ai', headers={'Authorization': 'Bearer ai-test-token'}) as ai, client.websocket_connect('/ws/elderly', headers=headers) as elderly:
                self.assertEqual(elderly.receive_json()['event_type'], 'connection_state')
                event = transcript(sequence=1)
                ai.send_json(event)
                ai.send_json(risk(event_id='risk-marker'))
                self.assertEqual(elderly.receive_json(), event)
                self.assertEqual(elderly.receive_json()['event_id'], 'risk-marker')
                ai.send_json(transcript(session='wrong-session', sequence=2))
                self.assertEqual(ai.receive_json()['event_type'], 'error')
                with server.connect_db() as db:
                    stored = db.execute('SELECT payload FROM incidents').fetchall()
                    self.assertEqual(len(stored), 1)
                    self.assertEqual(decrypt_alert(json.loads(stored[0][0]))['event_type'], 'risk_update')

    def test_samsung_caption_reaches_ai_and_risk_returns_to_phone(self):
        with TestClient(server.app) as client:
            headers = self.start(client)
            with client.websocket_connect('/ws/ai', headers={'Authorization': 'Bearer ai-test-token'}) as ai, client.websocket_connect('/ws/elderly', headers=headers) as elderly:
                elderly.receive_json()
                caption = dict(transcript(sequence=1), source='SAMSUNG_CAPTIONS')
                elderly.send_json(caption)
                self.assertEqual(ai.receive_json(), caption)
                ai.send_json(risk(event_id='caption-risk'))
                self.assertEqual(elderly.receive_json()['event_id'], 'caption-risk')

    def test_risk_event_accepts_optional_alert_priority(self):
        event = risk()
        event['alert_priority'] = 'URGENT'
        server.validators['risk_update'].validate(event)
        event['alert_priority'] = 'CRITICAL'
        with self.assertRaises(ValidationError):
            server.validators['risk_update'].validate(event)

    def test_alert_cooldown_suppresses_repeats_but_allows_escalations(self):
        normal = risk()
        state = dict(last_alert_at=100.0, last_alert_score=80, previous_signals=set())
        self.assertFalse(server.should_deliver_guardian_alert(normal, state, now=110.0))
        self.assertTrue(server.should_deliver_guardian_alert(normal, state, now=160.0))
        urgent = dict(normal, alert_priority='URGENT')
        self.assertTrue(server.should_deliver_guardian_alert(urgent, state, now=110.0))
        score_jump = dict(normal, risk_score=100)
        self.assertTrue(server.should_deliver_guardian_alert(score_jump, state, now=110.0))
        new_otp = dict(normal, triggered_signals=[dict(signal='OTP_SOLICITATION', weight=15, confidence=0.9)])
        self.assertTrue(server.should_deliver_guardian_alert(new_otp, state, now=110.0))
        continuing_otp = dict(new_otp)
        state['previous_signals'] = {'OTP_SOLICITATION'}
        self.assertFalse(server.should_deliver_guardian_alert(continuing_otp, state, now=110.0))

    def test_cooldown_suppresses_guardian_delivery_but_keeps_each_encrypted_incident(self):
        with TestClient(server.app) as client:
            headers = self.start(client)
            with client.websocket_connect('/ws/ai', headers={'Authorization': 'Bearer ai-test-token'}) as ai, client.websocket_connect('/ws/elderly', headers=headers) as elderly, client.websocket_connect('/ws/guardian', headers={'Authorization': 'Bearer guardian-test-token'}) as guardian:
                self.assertEqual(elderly.receive_json()['event_type'], 'connection_state')
                self.assertEqual(guardian.receive_json()['event_type'], 'guardian_ready')
                ai.send_json(risk(event_id='risk-first'))
                self.assertEqual(guardian.receive_json()['event_type'], 'encrypted_alert')
                self.assertEqual(elderly.receive_json()['event_id'], 'risk-first')
                ai.send_json(risk(event_id='risk-repeat'))
                self.assertEqual(elderly.receive_json()['event_id'], 'risk-repeat')
                with server.connect_db() as db:
                    self.assertEqual(db.execute('SELECT COUNT(*) FROM incidents').fetchone()[0], 2)
                    self.assertEqual(db.execute('SELECT COUNT(*) FROM guardian_outbox').fetchone()[0], 1)

    def test_offline_alert_and_session_survive_restart(self):
        with TestClient(server.app) as client:
            headers = self.start(client)
            with client.websocket_connect('/ws/ai', headers={'Authorization': 'Bearer ai-test-token'}) as ai, client.websocket_connect('/ws/elderly', headers=headers) as elderly:
                elderly.receive_json()
                ai.send_json(risk())
                elderly.receive_json()
        with TestClient(server.app) as client:
            self.assertIn('demo-session', client.get('/api/v1/session/status', headers=headers).json()['sessions'])
            with client.websocket_connect('/ws/ai', headers={'Authorization': 'Bearer ai-test-token'}) as ai, client.websocket_connect('/ws/elderly', headers=headers) as elderly:
                elderly.receive_json()
                ai.send_json(risk(event_id='risk-after-restart'))
                self.assertEqual(elderly.receive_json()['event_id'], 'risk-after-restart')
                with server.connect_db() as db:
                    self.assertEqual(db.execute('SELECT COUNT(*) FROM guardian_outbox').fetchone()[0], 1)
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

    def test_guardian_can_issue_one_use_enrollment_and_status_has_installation_id(self):
        guardian = {'Authorization': 'Bearer guardian-test-token'}
        with TestClient(server.app) as client:
            issued = client.post('/api/v1/guardian/enrollment', headers=guardian)
            self.assertEqual(issued.status_code, 200)
            grant = issued.json()['pairing_code']
            first = client.post('/api/v1/pair', json={'pairing_code': grant, 'device_id': 'replacement'})
            self.assertEqual(first.status_code, 200)
            headers = {'Authorization': 'Bearer ' + first.json()['device_token']}
            status = client.get('/api/v1/session/status', headers=headers).json()
            self.assertRegex(status['installation_id'], r'^[0-9a-f-]{36}$')
            again = client.post('/api/v1/pair', json={'pairing_code': grant, 'device_id': 'second'})
            self.assertEqual(again.status_code, 403)

    def test_new_guardian_grant_supersedes_bootstrap_and_prior_grant(self):
        guardian = {'Authorization': 'Bearer guardian-test-token'}
        with TestClient(server.app) as client:
            previous = client.post('/api/v1/guardian/enrollment', headers=guardian).json()['pairing_code']
            current = client.post('/api/v1/guardian/enrollment', headers=guardian).json()['pairing_code']
            for code in ('test-enrollment-code', previous):
                result = client.post('/api/v1/pair', json={'pairing_code': code, 'device_id': 'phone'})
                self.assertEqual(result.status_code, 403)
            self.assertEqual(client.post('/api/v1/pair', json={'pairing_code': current, 'device_id': 'phone'}).status_code, 200)

    def test_repair_preserves_session_and_bridge_identity(self):
        with TestClient(server.app) as client:
            old_headers = self.start(client)
            before = client.get('/api/v1/session/status', headers=old_headers).json()
            grant = client.post('/api/v1/guardian/enrollment', headers={'Authorization': 'Bearer guardian-test-token'}).json()['pairing_code']
            paired = client.post('/api/v1/pair', json={'pairing_code': grant, 'device_id': 'replacement'})
            self.assertEqual(paired.status_code, 200)
            new_headers = {'Authorization': 'Bearer ' + paired.json()['device_token']}
            after = client.get('/api/v1/session/status', headers=new_headers).json()
            self.assertEqual(after['installation_id'], before['installation_id'])
            self.assertIn('demo-session', after['sessions'])

    def test_issued_enrollment_expires_and_validation_does_not_echo_secret(self):
        with TestClient(server.app) as client:
            issued = client.post('/api/v1/guardian/enrollment', headers={'Authorization': 'Bearer guardian-test-token'})
            self.assertEqual(issued.status_code, 200)
            code = issued.json()['pairing_code']
            with server.connect_db() as db:
                db.execute('UPDATE enrollment SET expires_at = 0 WHERE code_hash = ?', (hashlib.sha256(code.encode()).hexdigest(),))
            rejected = client.post('/api/v1/pair', json={'pairing_code': code, 'device_id': 'phone'})
            self.assertEqual(rejected.status_code, 403)
            invalid = client.post('/api/v1/pair', json={'pairing_code': 'secret', 'device_id': 'phone'})
            self.assertEqual(invalid.status_code, 422)
            self.assertNotIn('secret', invalid.text)

    def test_settings_unlock_is_single_use_and_bound_to_current_pairing(self):
        guardian = {'Authorization': 'Bearer guardian-test-token'}
        with TestClient(server.app) as client:
            elderly = self.start(client)
            issued = client.post('/api/v1/guardian/settings-unlock', headers=guardian)
            self.assertEqual(issued.status_code, 200)
            code = issued.json()['unlock_code']
            redeemed = client.post('/api/v1/settings/unlock', headers=elderly, json={'unlock_code': code})
            self.assertEqual(redeemed.status_code, 200)
            self.assertEqual(client.post('/api/v1/settings/unlock', headers=elderly, json={'unlock_code': code}).status_code, 403)

    def test_settings_grant_cannot_unlock_after_device_credential_rotation(self):
        guardian = {'Authorization': 'Bearer guardian-test-token'}
        with TestClient(server.app) as client:
            elderly = self.start(client)
            code = client.post('/api/v1/guardian/settings-unlock', headers=guardian).json()['unlock_code']
            grant = client.post('/api/v1/guardian/enrollment', headers=guardian).json()['pairing_code']
            paired = client.post('/api/v1/pair', json={'pairing_code': grant, 'device_id': 'replacement'})
            new_elderly = {'Authorization': 'Bearer ' + paired.json()['device_token']}
            self.assertEqual(client.post('/api/v1/settings/unlock', headers=new_elderly, json={'unlock_code': code}).status_code, 403)
            self.assertEqual(client.post('/api/v1/settings/unlock', headers=elderly, json={'unlock_code': code}).status_code, 403)

    def test_non_status_command_reports_unavailable_without_phone(self):
        with TestClient(server.app) as client:
            self.start(client)
            command = dict(schema_version='1.0', event_type='guardian_command', command_id='guidance-offline', session_id='demo-session', action='SEND_SAFETY_GUIDANCE', issued_by='guardian_001', timestamp=datetime.now(timezone.utc).isoformat())
            with client.websocket_connect('/ws/guardian', headers={'Authorization': 'Bearer guardian-test-token'}) as guardian:
                guardian.receive_json()
                guardian.send_json(command)
                result = guardian.receive_json()
                self.assertEqual(result['outcome'], 'device_unavailable')
                self.assertEqual(result['action'], 'SEND_SAFETY_GUIDANCE')

    def test_guardian_can_list_session_ids_without_conversation_data(self):
        with TestClient(server.app) as client:
            self.start(client)
            response = client.get('/api/v1/guardian/sessions', headers={'Authorization': 'Bearer guardian-test-token'})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {'sessions': [{'session_id': 'demo-session', 'status': 'active'}]})
