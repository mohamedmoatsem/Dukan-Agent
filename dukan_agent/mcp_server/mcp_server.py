"""
MCP Server for DukanAgent.
Exposes tools: lookup_product, check_shipping, calculate_total.
Reads from products_db.csv and shipping_rates.json.
Runs on stdio transport for agent communication.
"""

import csv
import json
import os
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

# Paths relative to this file
_DIR = Path(__file__).parent
_PRODUCTS_CSV = _DIR / "products_db.csv"
_SHIPPING_JSON = _DIR / "shipping_rates.json"

mcp = FastMCP("DukanAgent MCP Server")


def _load_products() -> list[dict[str, Any]]:
    """Load all products from the CSV database."""
    products = []
    with open(_PRODUCTS_CSV, encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            products.append({
                "product_id": int(row["product_id"]),
                "product_name_ar": row["product_name_ar"],
                "product_name_en": row["product_name_en"],
                "price_sar": float(row["price_sar"]),
                "stock_quantity": int(row["stock_quantity"]),
            })
    return products


def _load_shipping() -> dict[str, Any]:
    """Load shipping rates from the JSON file."""
    with open(_SHIPPING_JSON, encoding="utf-8") as f:
        return json.load(f)


def _find_product(product_name: str) -> dict[str, Any] | None:
    """
    Find a product by Arabic or English name (case-insensitive partial match).

    Args:
        product_name: Product name to search for.

    Returns:
        Product dict if found, None otherwise.
    """
    products = _load_products()
    name_lower = product_name.lower().strip()
    for product in products:
        if (
            name_lower in product["product_name_ar"].lower()
            or name_lower in product["product_name_en"].lower()
        ):
            return product
    return None


@mcp.tool()
def lookup_product(product_name: str) -> dict[str, Any]:
    """
    Look up a product by name and return its details.

    Args:
        product_name: The Arabic or English product name to look up.

    Returns:
        Product details including price and stock, or an error message.
    """
    product = _find_product(product_name)
    if product is None:
        return {
            "found": False,
            "error": f"Product '{product_name}' not found in inventory.",
        }
    return {
        "found": True,
        "product_id": product["product_id"],
        "product_name_ar": product["product_name_ar"],
        "product_name_en": product["product_name_en"],
        "price_sar": product["price_sar"],
        "stock_quantity": product["stock_quantity"],
        "in_stock": product["stock_quantity"] > 0,
    }


@mcp.tool()
def check_shipping(city: str) -> dict[str, Any]:
    """
    Check shipping availability and cost to a given city.

    Args:
        city: The Arabic city name (e.g., الرياض, القاهرة, دبي).

    Returns:
        Shipping details including cost and delivery days.
    """
    data = _load_shipping()
    cities = data.get("cities", {})

    city_stripped = city.strip()
    if city_stripped not in cities:
        available = list(cities.keys())
        return {
            "found": False,
            "error": f"Shipping to '{city}' is not available.",
            "available_cities": available,
        }

    info = cities[city_stripped]
    return {
        "found": True,
        "city": city_stripped,
        "cost_sar": info["cost_sar"],
        "delivery_days": info["delivery_days"],
        "free_above": info["free_above"],
    }


@mcp.tool()
def calculate_total(product_name: str, city: str, quantity: int = 1) -> dict[str, Any]:
    """
    Calculate the total cost for a product including shipping to a city.

    Args:
        product_name: The Arabic or English product name.
        city: The Arabic destination city name.
        quantity: Number of units (default 1).

    Returns:
        Full order summary with product cost, shipping, and total.
    """
    product = _find_product(product_name)
    if product is None:
        return {
            "success": False,
            "error": f"Product '{product_name}' not found.",
        }

    data = _load_shipping()
    cities = data.get("cities", {})
    city_stripped = city.strip()

    if city_stripped not in cities:
        return {
            "success": False,
            "error": f"Shipping to '{city}' is not available.",
        }

    shipping_info = cities[city_stripped]
    product_total = product["price_sar"] * quantity
    shipping_cost = (
        0.0
        if product_total >= shipping_info["free_above"]
        else shipping_info["cost_sar"]
    )
    grand_total = product_total + shipping_cost
    free_shipping = product_total >= shipping_info["free_above"]

    return {
        "success": True,
        "product_name_ar": product["product_name_ar"],
        "product_name_en": product["product_name_en"],
        "price_per_unit_sar": product["price_sar"],
        "quantity": quantity,
        "product_total_sar": product_total,
        "city": city_stripped,
        "shipping_cost_sar": shipping_cost,
        "delivery_days": shipping_info["delivery_days"],
        "free_shipping": free_shipping,
        "grand_total_sar": grand_total,
        "in_stock": product["stock_quantity"] >= quantity,
        "available_stock": product["stock_quantity"],
    }


if __name__ == "__main__":
    mcp.run(transport="stdio")
