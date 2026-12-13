"""Redact high-risk identifiers before logs, dashboards, or optional cloud review."""

from __future__ import annotations

import re

_RULES = [
    ("OTP", re.compile(r"\b(?:otp|one[- ]time password|verification code|security code)\s*(?:is|:|#|number)?\s*[:#-]?\s*\d{4,8}\b", re.I)),
    ("AADHAAR", re.compile(r"\b\d{4}\s?\d{4}\s?\d{4}\b")),
    ("CARD", re.compile(r"\b(?:\d[ -]*?){13,19}\b")),
    ("PHONE", re.compile(r"(?<!\w)(?:\+?\d[\d .()\-]{7,}\d)(?!\w)")),
    ("EMAIL", re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I)),
    ("PAN", re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b", re.I)),
    ("ACCOUNT", re.compile(r"\b(?:account|acct)\s*(?:number|no\.?|#)?\s*[:#-]?\s*\d{8,18}\b", re.I)),
    ("UPI", re.compile(r"\b[a-z0-9._-]{2,}@[a-z]{2,}\b", re.I)),
]


def redact_pii(text: str, language: str = "en") -> str:
    """Replace identifiers with typed placeholders; language is reserved for locale rules."""
    result = text
    for label, pattern in _RULES:
        result = pattern.sub(f"[REDACTED_{label}]", result)
    return result
