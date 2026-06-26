"""
Arabic dialect detection for DukanAgent.
Detects Saudi, Egyptian, and Emirati dialects using keyword/pattern matching.
"""

from dataclasses import dataclass


@dataclass
class DialectResult:
    """Result of dialect detection."""

    dialect: str          # "saudi" | "egyptian" | "emirati" | "unknown"
    confidence: float     # 0.0 – 1.0
    matched_keywords: list[str]


# --- Keyword dictionaries -------------------------------------------------

_SAUDI_KEYWORDS: list[str] = [
    "يا غالي", "أبشر", "طيب", "توصيل", "يمدي", "يالله", "عادي",
    "وش", "اش", "كذا", "الحين", "هني", "بعدين", "ايش", "شو",
    "مره", "هيه", "ايوه", "لا والله", "بالعافية", "عيني",
]

_EGYPTIAN_KEYWORDS: list[str] = [
    "يا باشا", "دليفري", "فلوس", "كام", "حاجة", "ازيك", "ماشي",
    "عايز", "فين", "إيه", "بقى", "خالص", "يسطا", "يعني إيه",
    "يلا", "كده", "ولا إيه", "هنا", "دلوقتي", "إنت", "بكره",
]

_EMIRATI_KEYWORDS: list[str] = [
    "الطلب", "مب", "شحنه", "شي", "عقب", "أونه", "هيه",
    "ليش", "شفيق", "والله", "شو اللي", "زين", "كيفك",
    "واجد", "يبيلي", "دراهم", "فلوس ولا", "وين",
]

# Dialect-switch trigger phrases (cause mid-conversation switching)
_SWITCH_TRIGGERS: dict[str, list[str]] = {
    "saudi": [
        "باللهجة السعودية", "تكلم سعودي", "بالسعودي",
        "بلهجة سعودية",
    ],
    "egyptian": [
        "باللهجة المصرية", "تكلم مصري", "بالمصري",
        "بلهجة مصرية",
    ],
    "emirati": [
        "باللهجة الإماراتية", "تكلم إماراتي", "بالإماراتي",
        "بلهجة إماراتية",
    ],
}


def detect_dialect(text: str) -> DialectResult:
    """
    Detect the Arabic dialect of the given text.

    Uses keyword frequency scoring with confidence normalisation.

    Args:
        text: Input text from the customer (Arabic).

    Returns:
        DialectResult with detected dialect and confidence score.
    """
    text_lower = text.lower()
    scores: dict[str, int] = {"saudi": 0, "egyptian": 0, "emirati": 0}
    matched: dict[str, list[str]] = {"saudi": [], "egyptian": [], "emirati": []}

    for kw in _SAUDI_KEYWORDS:
        if kw in text_lower:
            scores["saudi"] += 1
            matched["saudi"].append(kw)

    for kw in _EGYPTIAN_KEYWORDS:
        if kw in text_lower:
            scores["egyptian"] += 1
            matched["egyptian"].append(kw)

    for kw in _EMIRATI_KEYWORDS:
        if kw in text_lower:
            scores["emirati"] += 1
            matched["emirati"].append(kw)

    total = sum(scores.values())
    if total == 0:
        return DialectResult(dialect="saudi", confidence=0.4, matched_keywords=[])

    best_dialect = max(scores, key=lambda d: scores[d])
    confidence = round(scores[best_dialect] / total, 2)

    # Boost confidence if the best dialect dominates
    if confidence < 0.5:
        confidence = 0.5  # tie → default to best match with neutral confidence

    return DialectResult(
        dialect=best_dialect,
        confidence=confidence,
        matched_keywords=matched[best_dialect],
    )


def detect_dialect_switch(text: str) -> str | None:
    """
    Check if the message contains an explicit dialect-switch request (Antigravity feature).

    Args:
        text: Input text from the customer.

    Returns:
        New dialect string if a switch was requested, None otherwise.
    """
    text_lower = text.lower()
    for dialect, triggers in _SWITCH_TRIGGERS.items():
        for trigger in triggers:
            if trigger in text_lower:
                return dialect
    return None
