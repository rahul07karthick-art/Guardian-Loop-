"""Pre-provisioned single-guardian AES-256-GCM envelope; no key exchange."""
import base64
import json
import os
import re
import secrets
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


def key() -> bytes:
    try:
        value = base64.b64decode(os.environ['GUARDIAN_ALERT_KEY'], validate=True)
        if len(value) != 32:
            raise ValueError('Invalid key size')
        return value
    except (KeyError, ValueError) as error:
        raise ValueError('Provision GUARDIAN_ALERT_KEY before processing alerts') from error


def redact_evidence(event: dict) -> dict:
    # Defense in depth for numeric secrets. Full multilingual redaction remains Module B's responsibility.
    def redact(text):
        return re.sub(r'(?<!\w)\+?\d[\d ()-]*(?!\w)', lambda match: '[REDACTED_NUMBER]' if sum(c.isdigit() for c in match[0]) >= 4 else match[0], text)
    result = json.loads(json.dumps(event))
    result['latest_turn']['redacted_text'] = redact(result['latest_turn']['redacted_text'])
    result['explanations'] = [redact(text) for text in result['explanations']]
    result['recommended_action'] = redact(result['recommended_action'])
    return result


def encrypt_alert(event: dict) -> dict:
    header = {name: event[name] for name in ('schema_version', 'event_id', 'session_id', 'timestamp')}
    header['event_type'] = 'encrypted_alert'
    nonce = secrets.token_bytes(12)
    aad = json.dumps(header, sort_keys=True, separators=(',', ':')).encode()
    encrypted = AESGCM(key()).encrypt(nonce, json.dumps(event).encode(), aad)
    return dict(header, nonce=base64.b64encode(nonce).decode(), ciphertext=base64.b64encode(encrypted).decode())


def decrypt_alert(envelope: dict) -> dict:
    header = {name: envelope[name] for name in ('schema_version', 'event_id', 'session_id', 'timestamp', 'event_type')}
    aad = json.dumps(header, sort_keys=True, separators=(',', ':')).encode()
    raw = AESGCM(key()).decrypt(base64.b64decode(envelope['nonce'], validate=True), base64.b64decode(envelope['ciphertext'], validate=True), aad)
    return json.loads(raw)
