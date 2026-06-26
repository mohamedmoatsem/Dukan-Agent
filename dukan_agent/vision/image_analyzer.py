"""
Vision module for DukanAgent.
Sends product images to Gemini 2.5 Flash (multimodal) for identification,
then matches the identified product against the local inventory.
"""

from __future__ import annotations

import base64
import os
from pathlib import Path
from typing import Any

import google.genai as genai
from google.genai import types as genai_types

from dukan_agent.tools.inventory_tools import find_product_by_name, get_all_products


# ── Gemini client ────────────────────────────────────────────────────────────

def _get_client() -> genai.Client:
    """Return a Gemini client configured for Replit AI Integrations."""
    base_url = os.environ.get("AI_INTEGRATIONS_GEMINI_BASE_URL")
    api_key = os.environ.get("AI_INTEGRATIONS_GEMINI_API_KEY", "placeholder")
    if base_url:
        return genai.Client(api_key=api_key, http_options={"base_url": base_url})
    return genai.Client(api_key=api_key)


# ── Image loading ─────────────────────────────────────────────────────────────

def _load_image_bytes(image_path: str | Path) -> tuple[bytes, str]:
    """
    Load an image file and return its raw bytes + MIME type.

    Supported formats: JPEG, PNG, WEBP, GIF.

    Args:
        image_path: Path to the image file.

    Returns:
        Tuple of (image_bytes, mime_type).

    Raises:
        FileNotFoundError: If the image file does not exist.
        ValueError: If the file extension is unsupported.
    """
    path = Path(image_path)
    if not path.exists():
        raise FileNotFoundError(f"Image not found: {image_path}")

    ext = path.suffix.lower()
    mime_map = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
        ".gif": "image/gif",
    }
    mime = mime_map.get(ext)
    if mime is None:
        raise ValueError(f"Unsupported image format: {ext}. Use JPG, PNG, WEBP, or GIF.")

    return path.read_bytes(), mime


# ── Gemini Vision call ────────────────────────────────────────────────────────

_CATALOG_HINT = """
Products available in our store (Arabic names / English names):
{catalog}
"""

_VISION_PROMPT = """
You are a product recognition assistant for an Arabic e-commerce store.

Look at this product image carefully and identify what it is.

{catalog_hint}

Instructions:
1. Identify the product shown in the image.
2. Match it as closely as possible to one of the catalog products listed above.
3. Respond ONLY with valid JSON — no prose, no markdown fences.

JSON format:
{{
  "identified_product_en": "<English product name>",
  "identified_product_ar": "<Arabic product name if known, else null>",
  "catalog_match": "<exact product_name_en from catalog, or null if no match>",
  "confidence": <float 0.0-1.0>,
  "description": "<1-sentence description of what you see in the image>"
}}
"""


def identify_product_from_image(image_path: str | Path) -> dict[str, Any]:
    """
    Send a product image to Gemini 2.5 Flash and identify the product.

    The identified product is then matched against the local inventory.

    Args:
        image_path: Path to the product image file.

    Returns:
        Dict with:
            - identified_product_en: English name Gemini identified
            - identified_product_ar: Arabic name if known
            - catalog_match: Matched product name from inventory (or None)
            - confidence: Model confidence score (0.0–1.0)
            - description: What Gemini sees in the image
            - inventory: Full inventory dict if a match was found, else None
            - error: Error message if something went wrong
    """
    # Build catalog hint for the prompt
    products = get_all_products()
    catalog_lines = "\n".join(
        f"  - {p['product_name_en']} / {p['product_name_ar']} — {p['price_sar']} SAR"
        for p in products
    )
    catalog_hint = _CATALOG_HINT.format(catalog=catalog_lines)
    prompt = _VISION_PROMPT.format(catalog_hint=catalog_hint)

    # Load image
    try:
        image_bytes, mime_type = _load_image_bytes(image_path)
    except (FileNotFoundError, ValueError) as exc:
        return {"error": str(exc), "catalog_match": None, "inventory": None}

    # Gemini multimodal call
    client = _get_client()
    try:
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=[
                genai_types.Part.from_bytes(data=image_bytes, mime_type=mime_type),
                genai_types.Part.from_text(text=prompt),
            ],
            config=genai_types.GenerateContentConfig(
                max_output_tokens=512,
                temperature=0.1,
            ),
        )
    except Exception as exc:
        return {"error": f"Gemini API error: {exc}", "catalog_match": None, "inventory": None}

    raw = (response.text or "{}").strip()
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]
    raw = raw.strip()

    import json
    try:
        result: dict[str, Any] = json.loads(raw)
    except json.JSONDecodeError:
        return {
            "error": "Could not parse Gemini response as JSON.",
            "raw_response": raw,
            "catalog_match": None,
            "inventory": None,
        }

    # Try to match catalog_match against inventory
    match_name = result.get("catalog_match") or result.get("identified_product_en", "")
    inventory = None
    if match_name:
        product = find_product_by_name(match_name)
        if product is None and result.get("identified_product_ar"):
            product = find_product_by_name(result["identified_product_ar"])
        if product:
            inventory = product

    result["inventory"] = inventory
    result.setdefault("error", None)
    return result


def format_vision_response(
    vision_result: dict[str, Any],
    dialect: str = "saudi",
) -> str:
    """
    Format the vision identification result as a dialect-appropriate Arabic response.

    Args:
        vision_result: Dict returned by identify_product_from_image().
        dialect: "saudi" | "egyptian" | "emirati".

    Returns:
        Natural language response string in Arabic.
    """
    if vision_result.get("error") and not vision_result.get("inventory"):
        errors = {
            "saudi": "ما قدرت أحلل الصورة يا غالي. جرب صورة أوضح.",
            "egyptian": "ما قدرتش أحلل الصورة يا باشا. جرب صورة تانية.",
            "emirati": "ما قدرت أحلل الصورة. جرب صورة ثانية.",
        }
        return errors.get(dialect, errors["saudi"])

    description = vision_result.get("description", "")
    confidence = vision_result.get("confidence", 0)
    inventory = vision_result.get("inventory")

    if inventory is None:
        no_match = {
            "saudi": (
                f"شفت في الصورة: {description} "
                "لكن ما لقيت هذا المنتج في مخزوننا يا غالي."
            ),
            "egyptian": (
                f"شفت في الصورة: {description} "
                "بس مش موجود عندنا يا باشا."
            ),
            "emirati": (
                f"شفت في الصورة: {description} "
                "بس مب موجود عندنا."
            ),
        }
        return no_match.get(dialect, no_match["saudi"])

    name_ar = inventory["product_name_ar"]
    price = inventory["price_sar"]
    stock = inventory["stock_quantity"]
    conf_pct = int(confidence * 100)

    in_stock_phrase = {
        "saudi": f"وعندنا {stock} قطعة متوفرة." if stock > 0 else "للأسف ما عنده كمية الحين.",
        "egyptian": f"وعندنا {stock} قطعة متاحة." if stock > 0 else "للأسف خلصت دلوقتي.",
        "emirati": f"وعندنا {stock} قطعة." if stock > 0 else "للأسف خلص.",
    }

    responses = {
        "saudi": (
            f"أبشر يا غالي! شفت في الصورة {name_ar} "
            f"(نسبة التطابق {conf_pct}٪). "
            f"سعره {price:.0f} ريال، {in_stock_phrase['saudi']}"
        ),
        "egyptian": (
            f"ماشي يا باشا! شفت في الصورة {name_ar} "
            f"(نسبة التطابق {conf_pct}٪). "
            f"سعره {price:.0f} ريال، {in_stock_phrase['egyptian']}"
        ),
        "emirati": (
            f"هيه! شفت في الصورة {name_ar} "
            f"(نسبة التطابق {conf_pct}٪). "
            f"سعره {price:.0f} درهم، {in_stock_phrase['emirati']}"
        ),
    }
    return responses.get(dialect, responses["saudi"])
