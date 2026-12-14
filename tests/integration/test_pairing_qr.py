import json
import os
import tempfile
import unittest
from pathlib import Path
from backend.bridge.pairing_qr import payload, save_qr
from backend.bridge.private_files import is_private_file


class PairingQrTests(unittest.TestCase):
    def test_expected_payload(self):
        result = json.loads(payload('https://bridge.local:8443', 'one-time-test-code'))
        self.assertEqual(result, dict(type='guardian_pairing', schema_version='1.0', backend_url='https://bridge.local:8443', pairing_code='one-time-test-code'))

    def test_rejects_non_origin_addresses(self):
        for url in ['file:///private', 'https://user:pass@host', 'http://host/path', 'http://host?token=value', 'http://host#fragment']:
            with self.subTest(url=url), self.assertRaises(ValueError):
                payload(url, 'one-time-test-code')

    def test_requires_valid_code_length(self):
        for code in ['', 'short', 'x' * 129]:
            with self.assertRaises(ValueError):
                payload('https://bridge.local', code)

    def test_settings_unlock_qr_uses_its_own_payload_type(self):
        result = json.loads(payload('https://bridge.local', 'x' * 32, 'guardian_settings_unlock'))
        self.assertEqual(result['type'], 'guardian_settings_unlock')
        self.assertEqual(result['unlock_code'], 'x' * 32)
        self.assertNotIn('pairing_code', result)

    def test_qr_file_is_private_and_never_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'grant.svg'
            save_qr(payload('https://bridge.local', 'one-time-test-code'), path)
            self.assertTrue(is_private_file(path))
            with self.assertRaises(FileExistsError):
                save_qr(payload('https://bridge.local', 'one-time-test-code'), path)
