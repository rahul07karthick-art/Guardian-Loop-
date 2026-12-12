import base64
import copy
import os
import secrets
import unittest
from unittest.mock import patch
from cryptography.exceptions import InvalidTag
from backend.bridge.alert_crypto import encrypt_alert, decrypt_alert, redact_evidence


class EncryptionTests(unittest.TestCase):
    def test_unique_nonce_roundtrip_and_integrity(self):
        event = dict(schema_version='1.0', event_id='event-one', session_id='session-one', timestamp='2026-12-12T00:00:00Z', event_type='risk_update')
        with patch.dict(os.environ, {'GUARDIAN_ALERT_KEY': base64.b64encode(secrets.token_bytes(32)).decode()}):
            one, two = encrypt_alert(event), encrypt_alert(event)
            self.assertNotEqual(one['nonce'], two['nonce'])
            self.assertEqual(decrypt_alert(one), event)
            for field in ('ciphertext', 'event_id', 'session_id'):
                altered = copy.deepcopy(one)
                if field == 'ciphertext':
                    data = bytearray(base64.b64decode(altered[field])); data[0] ^= 1
                    altered[field] = base64.b64encode(data).decode()
                else:
                    altered[field] += '-changed'
                with self.assertRaises(InvalidTag):
                    decrypt_alert(altered)

    def test_numeric_pii_is_redacted_in_all_evidence(self):
        event = dict(latest_turn={'redacted_text': 'OTP 123456 phone +91 98765 43210 account 123456789012'}, explanations=['OTP 123456'], recommended_action='Never share 123456')
        self.assertNotIn('123456', str(redact_evidence(event)))
        self.assertNotIn('98765', str(redact_evidence(event)))

    def test_missing_key_fails_closed(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ValueError):
                encrypt_alert(dict(schema_version='1.0', event_id='event', session_id='session', timestamp='now'))
