"""Stable rule-based signals. Transcript content is treated as untrusted input."""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Iterable


@dataclass(frozen=True)
class SignalDefinition:
    id: str
    label: str
    weight: int
    severity: str
    patterns: tuple[str, ...]
    languages: tuple[str, ...] = ("en",)


SIGNALS: dict[str, SignalDefinition] = {
    "AUTHORITY_IMPERSONATION": SignalDefinition("AUTHORITY_IMPERSONATION", "Authority impersonation", 15, "high", (
        r"\b(?:i am|this is|calling from) (?:your )?(?:bank|police|government|tax department|court| rbi)\b",
        r"\b(?:bank|police|government|tax department|court) (?:officer|official|department)\b",
        r"\b(?:officer|agent)\b.{0,45}\b(?:police|bank|cyber crime|tax department)\b",
        r"\bநான் உங்கள் வங்கி(?:யிலிருந்து)? பேசுகிறேன்\b", r"\bमैं (?:आपके )?बैंक से बोल रहा हूं\b",
    ), ("en", "ta", "hi")),
    "ENFORCED_SECRECY": SignalDefinition("ENFORCED_SECRECY", "Enforced secrecy", 15, "high", (
        r"\b(?:keep|keep this|don't tell|do not tell|tell nobody|between us|stay on the line)\b",
        r"\bயாரிடமும் சொல்லாதீர்கள்\b", r"किसी को\s+(?:मत|मद)\s+(?:बताना|बताइए)",
    ), ("en", "ta", "hi")),
    "OTP_SOLICITATION": SignalDefinition("OTP_SOLICITATION", "OTP solicitation", 15, "critical", (
        r"\b(?:otp|o[. -]*t[. -]*p|ot|old here|one[- ]time password|verification code|security code)\b.{0,45}\b(?:tell|share|read|send|give|дикт|बत|சொல்|பகிர்)",
        r"\b(?:tell|share|read|send|give)\b.{0,35}\b(?:otp|o[. -]*t[. -]*p|ot|old here|one[- ]time password|verification code|security code)\b",
        r"(?:otp|ओ\s*टी\s*पी|ओटीपी|\u0905\u091f\u0940\s*\u092a\u0940|ஒருமுறை கடவுச்சொல்).{0,45}(?:बताइए|बताए\w*|साझा|சொல்லுங்கள்|பகிருங்கள்)",
        r"(?:अटीपी|अटी\s*पी).{0,45}(?:बताइए|बताए\w*)",
    ), ("en", "ta", "hi")),
    "PIN_SOLICITATION": SignalDefinition("PIN_SOLICITATION", "PIN solicitation", 15, "critical", (
        r"\b(?:tell|share|read|send|give|reveal)\b.{0,25}\b(?:pin|atm pin|upi pin)\b",
        r"\b(?:pin|atm pin|upi pin)\b.{0,30}\b(?:बताइए|साझा|சொல்லுங்கள்|பகிருங்கள்)\b",
    ), ("en", "ta", "hi")),
    "ARTIFICIAL_URGENCY": SignalDefinition("ARTIFICIAL_URGENCY", "Artificial urgency", 10, "medium", (
        r"\b(?:immediately|right now|urgent|within (?:\d+|one|two|five) minutes|act now|last chance)\b",
        r"\bஉடனே|அவசரம்\b", r"\bतुरंत|अभी|जल्दी\b",
    ), ("en", "ta", "hi")),
    "THREATS_INTIMIDATION": SignalDefinition("THREATS_INTIMIDATION", "Threats or intimidation", 10, "high", (
        r"\b(?:you will be arrested|arrest warrant|warrant will be issued|legal action|we will prosecute|police will come|fined)\b",
        r"\bகைது செய்யப்படுவீர்கள்\b", r"\bगिरफ्तार|जेल भेज\w*\b",
    ), ("en", "ta", "hi")),
    "REMOTE_ACCESS_REQUEST": SignalDefinition("REMOTE_ACCESS_REQUEST", "Remote access request", 10, "high", (
        r"\b(?:install|download)\b.{0,40}\b(?:any\s*desk|teamviewer|remote access|screen sharing|quick support)\b",
        r"\b(?:any\s*desk|teamviewer|remote access|screen sharing)\b",
    )),
    "FINANCIAL_TRANSFER_REQUEST": SignalDefinition("FINANCIAL_TRANSFER_REQUEST", "Financial transfer request", 10, "high", (
        r"\b(?:transfer|wire|send|pay)\b.{0,35}\b(?:money|funds|rupees|₹|account|upi)\b",
        r"\b(?:send|transfer) (?:me )?(?:the )?money\b",
        r"\bபணம் அனுப்புங்கள்\b", r"\bपैसे (?:भेज|ट्रांसफर)\w*\b",
    ), ("en", "ta", "hi")),
    "ACCOUNT_SUSPENSION_THREAT": SignalDefinition("ACCOUNT_SUSPENSION_THREAT", "Account suspension threat", 5, "medium", (
        r"\b(?:account|card|upi)\b.{0,35}\b(?:blocked|suspended|deactivated|will be closed)\b",
        r"\b(?:blocked|suspended|deactivated)\b.{0,35}\b(?:account|card|upi)\b",
    )),
    "UNUSUAL_PAYMENT_REQUEST": SignalDefinition("UNUSUAL_PAYMENT_REQUEST", "Unusual payment request", 5, "medium", (
        r"\b(?:gift card|crypto(?:currency)?|bitcoin|western union|payment in advance|pay a fee to receive)\b",
        r"\b(?:கிஃப்ட் கார்டு|பரிசு அட்டை)\b", r"\b(?:गिफ्ट कार्ड|क्रिप्टो)\b",
    ), ("en", "ta", "hi")),
    "PERSONAL_DATA_EXTRACTION": SignalDefinition("PERSONAL_DATA_EXTRACTION", "Personal data extraction", 5, "medium", (
        r"\b(?:tell|share|read|confirm|send)\b.{0,35}\b(?:aadhaar|aadhar|social security|full card number|cvv|date of birth|account number)\b",
        r"\b(?:aadhaar|aadhar|cvv)\b.{0,35}\b(?:बताइए|சொல்லுங்கள்)\b",
    ), ("en", "ta", "hi")),
    "MODEL_SCAM_CLASSIFICATION": SignalDefinition("MODEL_SCAM_CLASSIFICATION", "Locally trained scam-text model match", 10, "medium", (), ("en",)),
}

_NEGATION = re.compile(r"\b(?:never|don't|do not|never share|shouldn't|should not|avoid|not asking for)\b", re.I)
_BENIGN_GIFT = re.compile(r"\b(?:birthday|gift|present|family|daughter|son|grandchild|surprise|party)\b", re.I)


def _language_ok(definition: SignalDefinition, language: str | None) -> bool:
    if not language:
        return True
    code = language.lower().split("-")[0]
    return code in definition.languages or "en" in definition.languages


def _context_suppresses(signal_id: str, text: str, match: re.Match[str]) -> bool:
    before = text[max(0, match.start() - 45):match.start()]
    # Safety advice describing a scam is not itself a solicitation.
    if signal_id in {"OTP_SOLICITATION", "PIN_SOLICITATION"} and _NEGATION.search(before):
        return True
    # Gift-card keywords alone are common in benign family conversations.
    if signal_id == "UNUSUAL_PAYMENT_REQUEST" and _BENIGN_GIFT.search(text):
        return True
    if signal_id in {"FINANCIAL_TRANSFER_REQUEST", "PERSONAL_DATA_EXTRACTION"} and _NEGATION.search(before):
        return True
    return False


def classify_signals(text: str, language: str = "en") -> list[dict[str, object]]:
    """Return one evidence-backed finding per stable signal ID."""
    findings: list[dict[str, object]] = []
    for signal_id, definition in SIGNALS.items():
        if not _language_ok(definition, language):
            continue
        for pattern in definition.patterns:
            match = re.search(pattern, text, re.I)
            if not match or _context_suppresses(signal_id, text, match):
                continue
            findings.append({
                "signal": signal_id,
                "label": definition.label,
                "weight": definition.weight,
                "severity": definition.severity,
                "confidence": 0.82 if language.lower().startswith("en") else 0.68,
                "evidence_text": match.group(0),
            })
            break
    return findings
