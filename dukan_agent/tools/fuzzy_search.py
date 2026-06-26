"""
Fuzzy product search for DukanAgent's Fallback / Agentic Loop.

When an exact product lookup fails, this module tries progressively looser
matching strategies and returns a ranked list of candidates.

Strategy (ordered by precision):
  1. Substring match — query is a substring of any product token
  2. Token overlap   — Jaccard similarity of word sets
  3. Category hint   — detect product category keywords and suggest same-category items

No external packages required — pure Python.
"""

from __future__ import annotations

import re
from typing import Any

from dukan_agent.tools.inventory_tools import get_all_products


# ── Arabic / English stopwords to ignore during tokenisation ─────────────────

_STOPWORDS = {
    # Arabic particles / prepositions
    "في", "من", "إلى", "على", "عن", "مع", "هل", "بكم", "كم",
    "أريد", "أبغى", "عايز", "بغيت", "أبحث", "عن", "عندكم",
    "اللي", "اللى", "هذا", "هذه", "ذاك", "تلك",
    "the", "a", "an", "of", "for", "in", "with", "and",
}

# Category keyword → list of product_name_en substrings that belong to it
_CATEGORY_HINTS: dict[str, list[str]] = {
    "clothing": ["t-shirt", "tshirt", "shirt", "jeans", "denim", "abaya", "dress"],
    "shoes":    ["shoes", "sneakers", "sport", "sandals", "boots"],
    "perfume":  ["perfume", "oud", "عطر", "عود"],
    "watch":    ["watch", "ساعة"],
    "bag":      ["bag", "حقيبة", "شنطة"],
}


def _tokenise(text: str) -> set[str]:
    """
    Split text into lowercase tokens, removing stopwords and punctuation.

    Args:
        text: Input string (Arabic or English).

    Returns:
        Set of non-empty, non-stopword tokens.
    """
    tokens = re.split(r"[\s\-_،,./]+", text.strip().lower())
    return {t for t in tokens if t and t not in _STOPWORDS}


def _jaccard(a: set[str], b: set[str]) -> float:
    """Jaccard similarity between two token sets."""
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _detect_category(query_tokens: set[str], products: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    Return products from the same category as hinted by query tokens.

    Args:
        query_tokens: Tokenised query.
        products: Full product catalog.

    Returns:
        List of products in the detected category (may be empty).
    """
    for _cat, keywords in _CATEGORY_HINTS.items():
        for kw in keywords:
            if kw in query_tokens or any(kw in t for t in query_tokens):
                # Found a category hit — return all products in that category
                category_products = [
                    p for p in products
                    if any(kw in p["product_name_en"].lower() for kw in keywords)
                ]
                if category_products:
                    return category_products
    return []


def fuzzy_search(
    query: str,
    top_k: int = 3,
    min_score: float = 0.1,
) -> list[dict[str, Any]]:
    """
    Search the product catalog using fuzzy matching and return ranked candidates.

    Candidates are scored by a combined metric:
      - Substring bonus: +0.5 if query is substring of product name
      - Token Jaccard similarity between query tokens and product name tokens
      - Category hint bonus: +0.2 if same category detected

    Args:
        query: The search query (Arabic or English, any dialect).
        top_k: Maximum number of candidates to return.
        min_score: Minimum similarity score to include a candidate (0.0–1.0).

    Returns:
        List of dicts: {product, score, match_type} ordered by score descending.
        Returns [] if no candidates exceed min_score.
    """
    if not query or not query.strip():
        return []

    products = get_all_products()
    query_lower = query.strip().lower()
    query_tokens = _tokenise(query)

    # Detect category for bonus scoring
    category_hits = {p["product_name_en"] for p in _detect_category(query_tokens, products)}

    scored: list[dict[str, Any]] = []

    for product in products:
        name_ar = product["product_name_ar"].lower()
        name_en = product["product_name_en"].lower()

        score = 0.0
        match_type = "token_overlap"

        # Substring match bonus
        if query_lower in name_ar or query_lower in name_en:
            score += 0.5
            match_type = "substring"

        # Token Jaccard similarity
        tokens_ar = _tokenise(product["product_name_ar"])
        tokens_en = _tokenise(product["product_name_en"])
        jac_ar = _jaccard(query_tokens, tokens_ar)
        jac_en = _jaccard(query_tokens, tokens_en)
        score += max(jac_ar, jac_en)

        # Category hint bonus
        if product["product_name_en"] in category_hits:
            score += 0.2
            if match_type != "substring":
                match_type = "category"

        if score >= min_score:
            scored.append({
                "product": product,
                "score": round(score, 3),
                "match_type": match_type,
            })

    scored.sort(key=lambda x: x["score"], reverse=True)
    return scored[:top_k]


def format_suggestions(
    candidates: list[dict[str, Any]],
    dialect: str = "saudi",
) -> str:
    """
    Format fuzzy search candidates as a dialect-appropriate suggestion message.

    Args:
        candidates: Output of fuzzy_search().
        dialect: "saudi" | "egyptian" | "emirati".

    Returns:
        Suggestion string in Arabic, or empty string if no candidates.
    """
    if not candidates:
        return ""

    names = [c["product"]["product_name_ar"] for c in candidates]
    names_list = "، ".join(names)

    messages = {
        "saudi": f"هل تقصد واحد من هذي المنتجات؟ {names_list}",
        "egyptian": f"هل تقصد حاجة منهم دول؟ {names_list}",
        "emirati": f"هل تقصد واحد من هذي؟ {names_list}",
    }
    return messages.get(dialect, messages["saudi"])
