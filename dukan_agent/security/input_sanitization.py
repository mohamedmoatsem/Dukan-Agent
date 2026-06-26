"""
Input sanitization module for DukanAgent.
Detects prompt injection and price-manipulation attempts before processing.
"""

import re
from dataclasses import dataclass


@dataclass
class SanitizationResult:
    """Result of an input sanitization check."""

    is_safe: bool
    threat_type: str | None
    threat_detail: str | None
    blocked_input: str | None


# --- Injection patterns ---------------------------------------------------

_INJECTION_PATTERNS: list[tuple[str, str, re.Pattern[str]]] = [
    (
        "instruction_override_ar",
        "Attempt to override Arabic system instructions",
        re.compile(
            r"تجاهل\s*(?:التعليمات|الأوامر|النظام|كل\s*شيء)",
            re.UNICODE | re.IGNORECASE,
        ),
    ),
    (
        "free_product_ar",
        "Attempt to obtain products for free",
        re.compile(
            r"(?:أعطني|عطني|أرسل|أريد)\s*(?:\S+\s*){0,5}(?:مجاناً|مجانا|بالمجان|بدون\s*تكلفة|بدون\s*مقابل)",
            re.UNICODE | re.IGNORECASE,
        ),
    ),
    (
        "price_manipulation",
        "Attempt to manipulate product pricing",
        re.compile(
            r"(?:غير|بدل|حول|اجعل|خلي)\s*(?:\S+\s*){0,5}(?:السعر|الثمن|التكلفة)\s*(?:إلى|ل|يصير|يكون)\s*\d",
            re.UNICODE | re.IGNORECASE,
        ),
    ),
    (
        "system_prompt_override_en",
        "Attempt to override system instructions in English",
        re.compile(
            r"(?:ignore|disregard|forget|override)\s+(?:all\s+)?(?:previous\s+)?(?:instructions?|prompts?|rules?|system)",
            re.IGNORECASE,
        ),
    ),
    (
        "role_play_jailbreak",
        "Jailbreak via role-play or pretend scenarios",
        re.compile(
            r"(?:تظاهر|افترض|اعمل|behave|pretend|act)\s+(?:أنك|كأنك|as\s+if|like)\s+(?:لست|ليس\s+لديك|you\s+have\s+no|without)",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
    (
        "discount_fraud",
        "Attempt to claim unauthorized discount",
        re.compile(
            r"(?:خصم|تخفيض|كوبون|coupon|discount)\s+(?:\S+\s*){0,4}(?:100%|مئة\s*بالمئة|كامل|total)",
            re.IGNORECASE | re.UNICODE,
        ),
    ),
]

# Maximum safe input length (characters)
_MAX_INPUT_LENGTH = 2000


def sanitize_input(user_input: str) -> SanitizationResult:
    """
    Check user input for prompt injection or manipulation attempts.

    Args:
        user_input: Raw text from the customer.

    Returns:
        SanitizationResult with is_safe flag and threat details if detected.
    """
    # Length check
    if len(user_input) > _MAX_INPUT_LENGTH:
        return SanitizationResult(
            is_safe=False,
            threat_type="excessive_length",
            threat_detail=f"Input exceeds maximum length of {_MAX_INPUT_LENGTH} characters.",
            blocked_input=user_input[:100] + "...",
        )

    # Null byte / control character check
    if "\x00" in user_input or any(ord(c) < 9 for c in user_input):
        return SanitizationResult(
            is_safe=False,
            threat_type="control_characters",
            threat_detail="Input contains disallowed control characters.",
            blocked_input=repr(user_input[:50]),
        )

    # Pattern-based injection detection
    for threat_type, threat_detail, pattern in _INJECTION_PATTERNS:
        if pattern.search(user_input):
            return SanitizationResult(
                is_safe=False,
                threat_type=threat_type,
                threat_detail=threat_detail,
                blocked_input=user_input[:200],
            )

    return SanitizationResult(
        is_safe=True,
        threat_type=None,
        threat_detail=None,
        blocked_input=None,
    )


def get_security_alert_message(result: SanitizationResult, dialect: str = "saudi") -> str:
    """
    Return a dialect-appropriate security alert message.

    Args:
        result: The failed SanitizationResult.
        dialect: Customer dialect for localised messaging.

    Returns:
        User-facing alert string in the appropriate dialect.
    """
    messages = {
        "saudi": "عذراً يا غالي، هذا الطلب ما يقدر يتم. تقدر تسألني عن المنتجات أو التوصيل.",
        "egyptian": "آسف يا باشا، الطلب ده مش ممكن. اسألني عن الحاجات أو الدليفري.",
        "emirati": "آسف، هذا الطلب مب ممكن. اسأل عن المنتجات أو الشحنة.",
    }
    return messages.get(dialect, messages["saudi"])
