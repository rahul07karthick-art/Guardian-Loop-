"""Authenticated encryption for guardian payloads using AES-GCM."""

from __future__ import annotations

import base64
import json
import os


def _key_bytes(guardian_key: bytes | str) -> bytes:
    raw = guardian_key.encode("utf-8") if isinstance(guardian_key, str) else guardian_key
    if len(raw) == 32:
        return raw
    raise ValueError("guardian_key must be a 32-byte AES-256 key")


def encrypt_alert(payload: dict, guardian_key: bytes | str) -> dict[str, str]:
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError as exc:  # pragma: no cover - dependency declared in requirements
        raise RuntimeError("Install cryptography to encrypt guardian alerts") from exc
    nonce = os.urandom(12)
    plaintext = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    ciphertext = AESGCM(_key_bytes(guardian_key)).encrypt(nonce, plaintext, b"guardian-shield-alert-v1")
    return {"algorithm": "AES-256-GCM", "nonce": base64.b64encode(nonce).decode(),
            "ciphertext": base64.b64encode(ciphertext).decode()}


def decrypt_alert(envelope: dict[str, str], guardian_key: bytes | str) -> dict:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    nonce = base64.b64decode(envelope["nonce"])
    ciphertext = base64.b64decode(envelope["ciphertext"])
    plaintext = AESGCM(_key_bytes(guardian_key)).decrypt(nonce, ciphertext, b"guardian-shield-alert-v1")
    return json.loads(plaintext)
