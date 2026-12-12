import json
import unittest
from backend.bridge.pairing_qr import payload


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
