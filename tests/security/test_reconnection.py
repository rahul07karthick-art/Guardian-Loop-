import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from datetime import datetime, timezone

from backend.bridge import server


class Socket:
    def __init__(self, token, events=()):
        self.headers = {'authorization': 'Bearer ' + token}
        self.events = iter(events)
        self.sent = []
        self.closed = None
    async def accept(self):
        pass
    async def close(self, code, reason):
        self.closed = code
    async def receive_json(self):
        try:
            return next(self.events)
        except StopIteration:
            raise server.WebSocketDisconnect()
    async def send_json(self, event):
        self.sent.append(event)


class RecoveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_paired_device_recovers_warning_and_deduplicates_risk(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(server, 'DB_PATH', Path(directory) / 'test.db'), patch.dict(os.environ, {'PAIRING_CODE': 'test-pair-code', 'AI_TOKEN': 'test-ai-token', 'GUARDIAN_ALERT_KEY': 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA='}), patch.dict(server.active_sessions, {}, clear=True):
                result = await server.pair(server.PairRequest(pairing_code='test-pair-code', device_id='phone'))
                await server.start_session(server.SessionRequest(session_id='session'), 'elderly')
                risk = dict(schema_version='1.0', event_type='risk_update', session_id='session', event_id='risk-one', timestamp=datetime.now(timezone.utc).isoformat(), risk_score=80, risk_level='CRITICAL', alert_triggered=True, language='en', privacy_mode='redacted', triggered_signals=[], explanations=['Caller requested a code'], latest_turn=dict(speaker='UNKNOWN_CALLER', language='en', redacted_text='Share [REDACTED_OTP]', is_final=True), recommended_action='Do not share codes.')
                await server.event_socket(Socket('test-ai-token', [risk, risk]), 'ai')
                first, second = Socket(result['device_token']), Socket(result['device_token'])
                await server.event_socket(first, 'elderly')
                await server.event_socket(second, 'elderly')
                self.assertEqual(first.sent, second.sent)
                self.assertEqual(second.sent[0]['latest_risk']['event_id'], 'risk-one')
                with server.connect_db() as db:
                    self.assertEqual(db.execute('SELECT COUNT(*) FROM incidents').fetchone()[0], 1)
                await server.end_session(server.SessionRequest(session_id='session'), 'elderly')
                ended = Socket(result['device_token'])
                await server.event_socket(ended, 'elderly')
                self.assertEqual(ended.sent[0]['sessions'], {})
                self.assertIsNone(ended.sent[0]['latest_risk'])
                rejected = Socket('invalid')
                await server.event_socket(rejected, 'elderly')
                self.assertEqual(rejected.closed, 4403)
