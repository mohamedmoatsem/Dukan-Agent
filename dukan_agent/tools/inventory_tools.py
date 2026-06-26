"""
Inventory tools for the Operations Agent.
Provides direct (non-MCP) product lookup for internal agent use.
"""

import csv
from pathlib import Path
from typing import Any

_PRODUCTS_CSV = Path(__file__).parent.parent / "mcp_server" / "products_db.csv"


def _load_products() -> list[dict[str, Any]]:
    """Load all products from the CSV database."""
    products: list[dict[str, Any]] = []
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


def find_product_by_name(product_name: str) -> dict[str, Any] | None:
    """
    Find a product by Arabic or English name using partial/fuzzy matching.

    Args:
        product_name: Product name to search (Arabic or English).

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


def get_all_products() -> list[dict[str, Any]]:
    """
    Return the full product catalog.

    Returns:
        List of all product dicts.
    """
    return _load_products()


def check_stock(product_name: str, required_quantity: int = 1) -> dict[str, Any]:
    """
    Check whether a product has sufficient stock.

    Args:
        product_name: Product name to check.
        required_quantity: Minimum required quantity (default 1).

    Returns:
        Dict with found, product details, and stock status.
    """
    product = find_product_by_name(product_name)
    if product is None:
        return {"found": False, "error": f"Product '{product_name}' not found."}

    has_stock = product["stock_quantity"] >= required_quantity
    return {
        "found": True,
        "product_name_ar": product["product_name_ar"],
        "product_name_en": product["product_name_en"],
        "price_sar": product["price_sar"],
        "stock_quantity": product["stock_quantity"],
        "in_stock": has_stock,
        "requested_quantity": required_quantity,
    }
