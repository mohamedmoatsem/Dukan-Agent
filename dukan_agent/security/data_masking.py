"""
Data masking module for DukanAgent.
Masks PII (phone numbers, addresses, payment cards) before logging.
"""

import re
from typing import Any


# --- Regex patterns -------------------------------------------------------

# Saudi: 05xxxxxxxx (10 digits starting with 05)
_SAUDI_PHONE = re.compile(r"\b05\d{8}\b")

# Egyptian: 01xxxxxxxxx (11 digits starting with 01)
_EGYPTIAN_PHONE = re.compile(r"\b01[0-9]\d{8}\b")

# UAE: 05xxxxxxxx (same format as Saudi, matched together)
_UAE_PHONE = re.compile(r"\b05\d{8}\b")

# Combined phone pattern (Saudi + UAE share the same pattern; Egyptian differs)
_PHONE_PATTERN = re.compile(
    r"\b(?:05\d{8}|01[0-9]\d{8})\b"
)

# Address keywords in Arabic
_ADDRESS_KEYWORDS = re.compile(
    r"[^،\n]*(?:شارع|حي|عمارة|فيلا|مجمع|بناية|طريق|منزل|بيت)[^،\n]*",
    re.UNICODE,
)

# Payment card: 13–19 digit runs (spaces or dashes allowed between groups)
_CARD_PATTERN = re.compile(
    r"\b(?:\d[ -]?){13,19}\b"
)


# --- Public API -----------------------------------------------------------

def mask_pii(text: str) -> str:
    """
    Mask all detected PII in the given text.

    Replacements:
        - Phone numbers → [CONFIDENTIAL_PHONE]
        - Address phrases → [CONFIDENTIAL_ADDRESS]
        - Payment card numbers → [CONFIDENTIAL_CARD]

    Args:
        text: Raw input/output text that may contain PII.

    Returns:
        Text with all PII replaced by placeholder tokens.
    """
    text = _PHONE_PATTERN.sub("[CONFIDENTIAL_PHONE]", text)
    text = _ADDRESS_KEYWORDS.sub("[CONFIDENTIAL_ADDRESS]", text)
    text = _CARD_PATTERN.sub("[CONFIDENTIAL_CARD]", text)
    return text


def mask_dict(data: dict[str, Any]) -> dict[str, Any]:
    """
    Recursively mask PII in all string values of a dict.

    Args:
        data: Dictionary that may contain PII in string values.

    Returns:
        New dict with all string values masked.
    """
    masked: dict[str, Any] = {}
    for key, value in data.items():
        if isinstance(value, str):
            masked[key] = mask_pii(value)
        elif isinstance(value, dict):
            masked[key] = mask_dict(value)
        elif isinstance(value, list):
            masked[key] = [
                mask_pii(v) if isinstance(v, str)
                else mask_dict(v) if isinstance(v, dict)
                else v
                for v in value
            ]
        else:
            masked[key] = value
    return masked


def safe_log(label: str, text: str) -> str:
    """
    Return a log-safe version of a text string with PII masked.

    Args:
        label: A label/prefix for the log entry.
        text: The text to mask.

    Returns:
        Formatted log string with PII removed.
    """
    return f"[LOG] {label}: {mask_pii(text)}"
