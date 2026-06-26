"""
Operations Agent for DukanAgent.
Backend-only agent that queries inventory and shipping.
Never talks to the user directly — returns structured data to the Gatekeeper.

Supported intents:
  price_inquiry, purchase_request, shipping_check, order_tracking,
  availability_check, complaint, return_request,
  product_recommendation, upsell_inquiry, unknown
"""

import os
from typing import Any

import google.genai as genai

from dukan_agent.tools.inventory_tools import find_product_by_name, get_all_products, check_stock
from dukan_agent.tools.shipping_tools import get_shipping_rate, calculate_shipping_cost


def _get_client() -> genai.Client:
    """Initialise the Gemini client with Replit AI Integrations credentials."""
    base_url = os.environ.get("AI_INTEGRATIONS_GEMINI_BASE_URL")
    api_key  = os.environ.get("AI_INTEGRATIONS_GEMINI_API_KEY", "placeholder")
    if base_url:
        return genai.Client(api_key=api_key, http_options={"base_url": base_url})
    return genai.Client(api_key=api_key)


def query_operations(
    intent: str,
    product_name: str | None = None,
    city: str | None = None,
    quantity: int = 1,
) -> dict[str, Any]:
    """
    Execute the appropriate backend query based on intent.

    This agent never talks to the user. It returns structured data that the
    Gatekeeper Agent uses to compose a dialect-appropriate reply.

    Args:
        intent: Detected intent (one of the supported intents listed above).
        product_name: Extracted product name (Arabic or English).
        city: Extracted destination city (Arabic).
        quantity: Requested product quantity.

    Returns:
        Structured dict with intent, product info, shipping info, and any
        intent-specific fields (suggestions, upsell candidates, etc.).
    """
    result: dict[str, Any] = {
        "product_found": False,
        "price":         0.0,
        "stock":         0,
        "shipping_cost": 0.0,
        "delivery_days": 0,
        "free_shipping": False,
        "intent":        intent,
    }

    # ── Product lookup (used by most intents) ─────────────────────────────
    if product_name:
        product = find_product_by_name(product_name)
        if product:
            result["product_found"]   = True
            result["price"]           = product["price_sar"]
            result["stock"]           = product["stock_quantity"]
            result["product_name_ar"] = product["product_name_ar"]
            result["product_name_en"] = product["product_name_en"]
            result["in_stock"]        = product["stock_quantity"] >= quantity
        else:
            result["error"] = f"Product '{product_name}' not found."

    # ── Shipping lookup ───────────────────────────────────────────────────
    if city:
        shipping = get_shipping_rate(city)
        if shipping["found"]:
            result["city"]          = shipping["city"]
            result["delivery_days"] = shipping["delivery_days"]

            if result["product_found"]:
                order_total    = result["price"] * quantity
                shipping_calc  = calculate_shipping_cost(order_total, city)
                result["shipping_cost"]  = shipping_calc.get("shipping_cost_sar", 0.0)
                result["free_shipping"]  = shipping_calc.get("is_free", False)
            else:
                result["shipping_cost"] = shipping["cost_sar"]
        else:
            result["shipping_error"] = shipping.get("error", "City not found.")

    # ── Order total (purchase_request) ────────────────────────────────────
    if result["product_found"] and city and result.get("city"):
        subtotal            = result["price"] * quantity
        result["order_total"] = subtotal + result["shipping_cost"]
        result["quantity"]    = quantity

    # ── Intent-specific extra fields ──────────────────────────────────────

    if intent == "availability_check" and result["product_found"]:
        result["availability_detail"] = check_stock(
            product_name or "", required_quantity=quantity
        )

    elif intent == "product_recommendation":
        # Return top-3 best-stocked products as recommendations
        all_products = get_all_products()
        top = sorted(all_products, key=lambda p: p["stock_quantity"], reverse=True)[:3]
        result["recommendations"] = top
        result["product_found"]   = True  # prevents "not found" path in Gatekeeper

    elif intent == "upsell_inquiry" and result["product_found"]:
        # Suggest products priced higher than the current one
        current_price = result["price"]
        all_products  = get_all_products()
        upsells = [
            p for p in all_products
            if p["price_sar"] > current_price and p["stock_quantity"] > 0
        ]
        upsells.sort(key=lambda p: p["price_sar"])
        result["upsell_candidates"] = upsells[:2]

    elif intent in ("complaint", "return_request"):
        # No extra DB lookup needed — Gatekeeper handles the response template
        result["product_found"] = True  # suppress "not found" fallback

    return result


def run_llm_structured_query(prompt: str) -> str:
    """
    Run a lightweight LLM call for complex entity resolution.

    Used when keyword extraction is insufficient (e.g. ambiguous product names).

    Args:
        prompt: Extraction prompt to send to Gemini.

    Returns:
        LLM response text.
    """
    client   = _get_client()
    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt,
    )
    return response.text or ""
