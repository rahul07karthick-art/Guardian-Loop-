"""Human-readable explanations and safety recommendations."""

from __future__ import annotations

from .signals import SIGNALS

_ACTIONS = {
    "MODEL_SCAM_CLASSIFICATION": "Pause before acting. Do not share codes, passwords, or financial details; verify the caller through an official contact channel.",
    "OTP_SOLICITATION": "Do not share any OTP. End the call and contact your bank using its official number.",
    "PIN_SOLICITATION": "Never share your PIN. End the call and contact your bank using its official number.",
    "REMOTE_ACCESS_REQUEST": "Do not install the app or share your screen. Ask a trusted person for help.",
    "FINANCIAL_TRANSFER_REQUEST": "Do not transfer money while on this call. Verify the request using a trusted number.",
    "ENFORCED_SECRECY": "Pause and speak with someone you trust before taking any action.",
    "AUTHORITY_IMPERSONATION": "Hang up and call the organization using a number from its official website or card.",
    "THREATS_INTIMIDATION": "Do not act under pressure. Verify any claim independently with a trusted person.",
    "ACCOUNT_SUSPENSION_THREAT": "Contact your bank through its official app or number to check your account.",
    "UNUSUAL_PAYMENT_REQUEST": "Do not pay with gift cards or cryptocurrency. Verify the request independently.",
    "PERSONAL_DATA_EXTRACTION": "Do not share identity or account details. Contact the organization through a trusted channel.",
    "ARTIFICIAL_URGENCY": "Take time to verify the request. A legitimate organization will allow you to call back.",
}


def generate_explanation(signals: list[dict[str, object]]) -> list[str]:
    return [
        f"{SIGNALS[str(item['signal'])].label} was detected in the conversation."
        for item in signals if str(item.get("signal")) in SIGNALS
    ]


def recommended_action(signals: list[dict[str, object]]) -> str:
    ids = [str(item.get("signal")) for item in signals]
    for priority in ("OTP_SOLICITATION", "PIN_SOLICITATION", "REMOTE_ACCESS_REQUEST", "FINANCIAL_TRANSFER_REQUEST"):
        if priority in ids:
            return _ACTIONS[priority]
    if ids:
        return _ACTIONS.get(ids[0], "Pause and verify the request with someone you trust.")
    return "Continue carefully. Never share passwords, PINs, or one-time codes."
