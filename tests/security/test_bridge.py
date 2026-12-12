import asyncio
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from backend.bridge import server


class BridgeSecurityTests(unittest.IsolatedAsyncioTestCase):
    async def test_authentication_fails_closed(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(HTTPException):
                await server.require_role('guardian', HTTPAuthorizationCredentials(scheme='Bearer', credentials='anything'))
        with patch.dict(os.environ, {'GUARDIAN_TOKEN': 'test-credential'}):
            self.assertEqual(await server.require_role('guardian', HTTPAuthorizationCredentials(scheme='Bearer', credentials='test-credential')), 'guardian')

    async def test_pairing_cannot_be_reused(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(server, 'DB_PATH', Path(directory) / 'test.db'), patch.dict(os.environ, {'PAIRING_CODE': 'test-pairing-code'}):
                request = server.PairRequest(pairing_code='test-pairing-code', device_id='device-one')
                result = await server.pair(request)
                self.assertEqual(result['status'], 'paired')
                self.assertTrue(server.valid_token('elderly', result['device_token']))
                self.assertFalse(server.valid_token('elderly', 'wrong-token'))
                with server.connect_db() as db:
                    self.assertNotIn(result['device_token'], str(db.execute('SELECT * FROM device_credentials').fetchall()))
                with self.assertRaises(HTTPException):
                    await server.pair(request)

    async def test_invalid_event_returns_no_sensitive_values(self):
        class Socket:
            headers = {'authorization': 'Bearer test-credential'}
            def __init__(self):
                self.sent = []
                self.events = iter([{'schema_version': '1.0', 'event_type': 'risk_update', 'text': 'secret OTP 123456'}])
            async def accept(self):
                pass
            async def receive_json(self):
                try:
                    return next(self.events)
                except StopIteration:
                    raise server.WebSocketDisconnect()
            async def send_json(self, event):
                self.sent.append(event)
        socket = Socket()
        with patch.dict(os.environ, {'AI_TOKEN': 'test-credential'}):
            await server.event_socket(socket, 'ai')
        self.assertEqual(socket.sent[0]['event_type'], 'error')
        self.assertNotIn('123456', json.dumps(socket.sent))

    async def test_rotated_device_socket_is_closed_before_processing_next_frame(self):
        class RotatingSocket:
            def __init__(self, token):
                self.headers = {'authorization': 'Bearer ' + token}
                self.sent = []
                self.closed = None
                self.received = False
            async def accept(self):
                pass
            async def receive_json(self):
                if self.received:
                    raise server.WebSocketDisconnect()
                self.received = True
                with server.connect_db() as db:
                    db.execute('UPDATE device_credentials SET token_hash = ?', (hashlib.sha256(b'new-token').hexdigest(),))
                return {'schema_version': '1.0', 'event_type': 'transcript'}
            async def send_json(self, event):
                self.sent.append(event)
            async def close(self, code, reason):
                self.closed = code

        with tempfile.TemporaryDirectory() as directory, patch.object(server, 'DB_PATH', Path(directory) / 'test.db'), patch.dict(os.environ, {'PAIRING_CODE': 'test-pairing-code'}):
            paired = await server.pair(server.PairRequest(pairing_code='test-pairing-code', device_id='old-phone'))
            socket = RotatingSocket(paired['device_token'])
            await server.event_socket(socket, 'elderly')
            self.assertEqual(socket.closed, 4403)
            self.assertEqual([event['event_type'] for event in socket.sent], ['connection_state'])

    async def test_broadcast_never_sends_to_rotated_device_socket(self):
        class Socket:
            def __init__(self, token):
                self.headers = {'authorization': 'Bearer ' + token}
                self.sent = []
            async def send_json(self, event):
                self.sent.append(event)

        with tempfile.TemporaryDirectory() as directory, patch.object(server, 'DB_PATH', Path(directory) / 'test.db'), patch.dict(os.environ, {'PAIRING_CODE': 'test-pairing-code'}), patch.object(server, 'clients', {'elderly': set(), 'guardian': set(), 'ai': set()}):
            paired = await server.pair(server.PairRequest(pairing_code='test-pairing-code', device_id='phone'))
            socket = Socket(paired['device_token'])
            server.clients['elderly'].add(socket)
            with server.connect_db() as db:
                db.execute('UPDATE device_credentials SET token_hash = ?', (hashlib.sha256(b'new-token').hexdigest(),))
            sent = await server.broadcast('elderly', {'event_type': 'risk_update', 'secret': 'sensitive'})
            self.assertEqual(sent, 0)
            self.assertEqual(socket.sent, [])

    async def test_request_status_returns_minimal_result_only_to_sender(self):
        class Socket:
            def __init__(self, token, event=None):
                self.headers = {'authorization': 'Bearer ' + token}
                self.event = event
                self.sent = []
            async def accept(self):
                pass
            async def receive_json(self):
                if self.event is None:
                    raise server.WebSocketDisconnect()
                event, self.event = self.event, None
                return event
            async def send_json(self, event):
                self.sent.append(event)
            async def close(self, **kwargs):
                pass

        with tempfile.TemporaryDirectory() as directory, patch.object(server, 'DB_PATH', Path(directory) / 'test.db'), patch.dict(os.environ, {'PAIRING_CODE': 'test-pairing-code', 'GUARDIAN_TOKEN': 'guardian-test-token'}), patch.object(server, 'active_sessions', {'demo-session': {'status': 'active'}}), patch.object(server, 'clients', {'elderly': set(), 'guardian': set(), 'ai': set()}):
            paired = await server.pair(server.PairRequest(pairing_code='test-pairing-code', device_id='phone'))
            device = Socket(paired['device_token'])
            server.clients['elderly'].add(device)
            other_guardian = Socket('guardian-test-token')
            server.clients['guardian'].add(other_guardian)
            event = {'schema_version': '1.0', 'event_type': 'guardian_command', 'command_id': 'status-one', 'session_id': 'demo-session', 'action': 'REQUEST_STATUS', 'issued_by': 'guardian_001', 'timestamp': datetime.now(timezone.utc).isoformat()}
            sender = Socket('guardian-test-token', event)
            await server.event_socket(sender, 'guardian')
            result = sender.sent[-1]
            self.assertEqual(result, {'schema_version': '1.0', 'event_type': 'guardian_command_result', 'command_id': 'status-one', 'session_id': 'demo-session', 'action': 'REQUEST_STATUS', 'outcome': 'status', 'session_active': True, 'device_connected': True})
            self.assertFalse(any(item.get('event_type') == 'guardian_command_result' for item in other_guardian.sent))


if __name__ == '__main__':
    unittest.main()
