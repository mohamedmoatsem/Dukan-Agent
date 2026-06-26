"""
User preference storage for DukanAgent.
Saves and retrieves per-user preferences (dialect, city, product, etc.) from SQLite.
"""

from __future__ import annotations

from typing import Any

from dukan_agent.memory.database import get_connection


# Well-known preference keys
PREF_DIALECT = "preferred_dialect"
PREF_CITY = "preferred_city"
PREF_LAST_PRODUCT = "last_product_inquired"
PREF_LAST_PRODUCT_AR = "last_product_inquired_ar"
PREF_INTERACTION_COUNT = "total_interaction_count"
PREF_FIRST_SEEN = "first_seen"


def set_preference(user_id: str, key: str, value: str) -> None:
    """
    Upsert a user preference key/value pair.

    Args:
        user_id: Unique customer identifier.
        key: Preference key (use the PREF_* constants for well-known keys).
        value: String value to store.
    """
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO user_preferences (user_id, pref_key, pref_value, updated_at)
            VALUES (?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(user_id, pref_key)
            DO UPDATE SET pref_value = excluded.pref_value,
                          updated_at = CURRENT_TIMESTAMP
            """,
            (user_id, key, value),
        )


def get_preference(user_id: str, key: str) -> str | None:
    """
    Retrieve a single user preference.

    Args:
        user_id: Unique customer identifier.
        key: Preference key to look up.

    Returns:
        Stored value string, or None if not found.
    """
    with get_connection() as conn:
        row = conn.execute(
            "SELECT pref_value FROM user_preferences WHERE user_id = ? AND pref_key = ?",
            (user_id, key),
        ).fetchone()
    return row["pref_value"] if row else None


def get_all_preferences(user_id: str) -> dict[str, str]:
    """
    Retrieve all stored preferences for a user.

    Args:
        user_id: Unique customer identifier.

    Returns:
        Dict of {key: value} for all stored preferences.
    """
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT pref_key, pref_value FROM user_preferences WHERE user_id = ?",
            (user_id,),
        ).fetchall()
    return {row["pref_key"]: row["pref_value"] for row in rows}


def increment_interaction_count(user_id: str) -> int:
    """
    Increment the total interaction count and return the new value.

    Args:
        user_id: Unique customer identifier.

    Returns:
        Updated interaction count.
    """
    current = get_preference(user_id, PREF_INTERACTION_COUNT)
    new_count = int(current or "0") + 1
    set_preference(user_id, PREF_INTERACTION_COUNT, str(new_count))
    return new_count


def record_product_interaction(
    user_id: str,
    product_name_ar: str,
    product_name_en: str | None,
    price_sar: float | None,
    city: str | None,
    interaction: str,
    dialect: str | None,
) -> None:
    """
    Log a product interaction (inquiry, purchase_request, or viewed).

    Also updates the last_product preference for quick retrieval.

    Args:
        user_id: Unique customer identifier.
        product_name_ar: Arabic product name.
        product_name_en: English product name (optional).
        price_sar: Product price in SAR (optional).
        city: Destination city if known.
        interaction: "inquiry" | "purchase_request" | "viewed".
        dialect: Active dialect at time of interaction.
    """
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO product_interactions
                (user_id, product_name_ar, product_name_en, price_sar, city, interaction, dialect)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (user_id, product_name_ar, product_name_en, price_sar, city, interaction, dialect),
        )

    # Keep "last product" preference up to date
    if product_name_en:
        set_preference(user_id, PREF_LAST_PRODUCT, product_name_en)
    set_preference(user_id, PREF_LAST_PRODUCT_AR, product_name_ar)
    if city:
        set_preference(user_id, PREF_CITY, city)


def get_frequent_products(user_id: str, limit: int = 3) -> list[dict[str, Any]]:
    """
    Return the products this user has interacted with most often.

    Args:
        user_id: Unique customer identifier.
        limit: Maximum results to return.

    Returns:
        List of dicts with product_name_ar, product_name_en, count.
    """
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT product_name_ar, product_name_en, COUNT(*) AS cnt
            FROM product_interactions
            WHERE user_id = ?
            GROUP BY product_name_ar
            ORDER BY cnt DESC
            LIMIT ?
            """,
            (user_id, limit),
        ).fetchall()
    return [dict(r) for r in rows]


def get_recent_products(user_id: str, limit: int = 5) -> list[dict[str, Any]]:
    """
    Return the most recently interacted products (distinct) for a user.

    Args:
        user_id: Unique customer identifier.
        limit: Maximum distinct products to return.

    Returns:
        List of dicts ordered by most recent first.
    """
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT DISTINCT product_name_ar, product_name_en, price_sar, city, created_at
            FROM product_interactions
            WHERE user_id = ?
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (user_id, limit),
        ).fetchall()
    return [dict(r) for r in rows]
