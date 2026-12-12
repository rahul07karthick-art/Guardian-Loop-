import asyncio
import json
import os
from pathlib import Path
import tempfile
import unittest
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


if __name__ == '__main__':
    unittest.main()
