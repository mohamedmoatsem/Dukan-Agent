"""
Shipping tools for the Operations Agent.
Provides direct (non-MCP) shipping rate lookup for internal agent use.
"""

import json
from pathlib import Path
from typing import Any

_SHIPPING_JSON = Path(__file__).parent.parent / "mcp_server" / "shipping_rates.json"


def _load_shipping() -> dict[str, Any]:
    """Load shipping rates from the JSON file."""
    with open(_SHIPPING_JSON, encoding="utf-8") as f:
        return json.load(f)


def get_shipping_rate(city: str) -> dict[str, Any]:
    """
    Get shipping rate for a given Arabic city name.

    Args:
        city: Arabic city name (e.g., الرياض, القاهرة, دبي).

    Returns:
        Shipping rate dict with cost, delivery days, and free shipping threshold.
    """
    data = _load_shipping()
    cities = data.get("cities", {})
    city_stripped = city.strip()

    if city_stripped not in cities:
        return {
            "found": False,
            "error": f"No shipping rates for '{city}'.",
            "available_cities": list(cities.keys()),
        }

    info = cities[city_stripped]
    return {
        "found": True,
        "city": city_stripped,
        "cost_sar": info["cost_sar"],
        "delivery_days": info["delivery_days"],
        "free_above": info["free_above"],
    }


def get_all_shipping_cities() -> list[str]:
    """
    Return all cities with configured shipping rates.

    Returns:
        List of city names in Arabic.
    """
    data = _load_shipping()
    return list(data.get("cities", {}).keys())


def calculate_shipping_cost(order_total_sar: float, city: str) -> dict[str, Any]:
    """
    Calculate shipping cost considering free-shipping thresholds.

    Args:
        order_total_sar: Product subtotal in SAR.
        city: Destination city name in Arabic.

    Returns:
        Dict with computed shipping cost and whether it is free.
    """
    rate = get_shipping_rate(city)
    if not rate["found"]:
        return rate

    is_free = order_total_sar >= rate["free_above"]
    cost = 0.0 if is_free else rate["cost_sar"]

    return {
        "found": True,
        "city": rate["city"],
        "shipping_cost_sar": cost,
        "is_free": is_free,
        "delivery_days": rate["delivery_days"],
        "free_above": rate["free_above"],
    }
