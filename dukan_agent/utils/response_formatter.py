"""
Dialect-aware response formatter for DukanAgent.
Generates natural Arabic responses in Saudi, Egyptian, or Emirati dialect.

Supported intents:
  price_inquiry, purchase_request, shipping_check, order_tracking,
  availability_check, complaint, return_request,
  product_recommendation, upsell_inquiry, unknown
"""

from typing import Any


# ── Product / shipping responses ─────────────────────────────────────────────

def format_product_response(
    dialect: str,
    product_data: dict[str, Any],
    shipping_data: dict[str, Any] | None = None,
) -> str:
    """
    Format a product inquiry response in the detected dialect.

    Args:
        dialect: "saudi" | "egyptian" | "emirati"
        product_data: Dict with product_name_ar, price_sar, stock_quantity.
        shipping_data: Optional dict with city, shipping_cost_sar, delivery_days, is_free.

    Returns:
        Localised response string.
    """
    name  = product_data.get("product_name_ar", "المنتج")
    price = product_data.get("price_sar", 0)
    stock = product_data.get("stock_quantity", 0)

    in_stock     = stock > 0
    stock_phrase = _stock_phrase(dialect, stock, in_stock)

    if shipping_data and shipping_data.get("found"):
        city     = shipping_data.get("city", "")
        ship_cost = shipping_data.get("shipping_cost_sar", 0)
        days     = shipping_data.get("delivery_days", 0)
        is_free  = shipping_data.get("is_free", False)
        shipping_phrase = _shipping_phrase(dialect, city, ship_cost, days, is_free)
    else:
        shipping_phrase = ""

    if dialect == "saudi":
        parts = [f"أبشر يا غالي، {name} بـ {price:.0f} ريال،", stock_phrase]
        if shipping_phrase:
            parts.append(shipping_phrase)
        return " ".join(parts)

    elif dialect == "egyptian":
        parts = [f"ماشي يا باشا، {name} بـ {price:.0f} ريال،", stock_phrase]
        if shipping_phrase:
            parts.append(shipping_phrase)
        return " ".join(parts)

    else:  # emirati
        parts = [f"هيه، {name} بـ {price:.0f} درهم،", stock_phrase]
        if shipping_phrase:
            parts.append(shipping_phrase)
        return " ".join(parts)


def _stock_phrase(dialect: str, quantity: int, in_stock: bool) -> str:
    """Return a dialect-specific stock availability phrase."""
    if not in_stock:
        phrases = {
            "saudi": "للأسف المنتج ما عنده كمية الحين.",
            "egyptian": "للأسف الحاجة دي خلصت دلوقتي.",
            "emirati": "للأسف المنتج خلص عقب شوي.",
        }
        return phrases.get(dialect, phrases["saudi"])

    phrases = {
        "saudi": f"وعندنا {quantity} قطعة متوفرة.",
        "egyptian": f"وعندنا {quantity} قطعة متاحة.",
        "emirati": f"وعندنا {quantity} قطعة متوفرة.",
    }
    return phrases.get(dialect, phrases["saudi"])


def _shipping_phrase(
    dialect: str, city: str, cost: float, days: int, is_free: bool
) -> str:
    """Return a dialect-specific shipping phrase."""
    if is_free:
        phrases = {
            "saudi": f"والتوصيل مجاناً للـ{city} ويوصلك خلال {days} أيام.",
            "egyptian": f"والدليفري مجاناً للـ{city} وهنوصلك في {days} أيام.",
            "emirati": f"والشحنة مجانية لـ{city} وتوصلك عقب {days} أيام.",
        }
    else:
        phrases = {
            "saudi": f"والتوصيل للـ{city} بـ {cost:.0f} ريال ويوصلك خلال {days} أيام.",
            "egyptian": f"والدليفري للـ{city} بـ {cost:.0f} ريال وهنوصلك في {days} أيام.",
            "emirati": f"والشحنة لـ{city} بـ {cost:.0f} درهم وتوصلك عقب {days} أيام.",
        }
    return phrases.get(dialect, phrases["saudi"])


def format_order_total(dialect: str, order_data: dict[str, Any]) -> str:
    """
    Format a complete order summary in the detected dialect.

    Args:
        dialect: "saudi" | "egyptian" | "emirati"
        order_data: Dict from calculate_total tool.

    Returns:
        Localised order summary string.
    """
    name          = order_data.get("product_name_ar", "المنتج")
    qty           = order_data.get("quantity", 1)
    product_total = order_data.get("product_total_sar", 0)
    ship_cost     = order_data.get("shipping_cost_sar", 0)
    grand         = order_data.get("grand_total_sar", 0)
    days          = order_data.get("delivery_days", 0)
    city          = order_data.get("city", "")
    is_free       = order_data.get("free_shipping", False)

    if dialect == "saudi":
        ship_note = "مجاناً" if is_free else f"{ship_cost:.0f} ريال"
        return (
            f"أبشر! ملخص طلبك: {qty}x {name} = {product_total:.0f} ريال، "
            f"التوصيل للـ{city} {ship_note}، الإجمالي {grand:.0f} ريال. "
            f"يوصلك خلال {days} أيام إن شاء الله."
        )
    elif dialect == "egyptian":
        ship_note = "مجاناً" if is_free else f"{ship_cost:.0f} ريال"
        return (
            f"ماشي! ملخص طلبك: {qty}x {name} = {product_total:.0f} ريال، "
            f"الدليفري للـ{city} {ship_note}، الإجمالي {grand:.0f} ريال. "
            f"هنوصلك في {days} أيام."
        )
    else:
        ship_note = "مجاناً" if is_free else f"{ship_cost:.0f} درهم"
        return (
            f"هيه! تفاصيل طلبك: {qty}x {name} = {product_total:.0f} درهم، "
            f"الشحنة لـ{city} {ship_note}، الإجمالي {grand:.0f} درهم. "
            f"يوصلك عقب {days} أيام."
        )


def format_not_found(
    dialect: str,
    query: str,
    suggestions: str = "",
) -> str:
    """
    Format a "product not found" message, optionally with fuzzy suggestions.

    Args:
        dialect: "saudi" | "egyptian" | "emirati"
        query: The searched product name.
        suggestions: Optional pre-formatted suggestion string from fuzzy_search.

    Returns:
        Localised not-found response string.
    """
    if suggestions:
        messages = {
            "saudi": (
                f"ما لقيت '{query}' بالضبط يا غالي، "
                f"لكن {suggestions} تقدر توضح وصف المنتج؟"
            ),
            "egyptian": (
                f"ما لقيتش '{query}' عندنا يا باشا، "
                f"بس {suggestions} تقدر توضح أكتر؟"
            ),
            "emirati": (
                f"ما لقيت '{query}' بالضبط، "
                f"بس {suggestions} تقدر توضح أكثر؟"
            ),
        }
    else:
        messages = {
            "saudi": (
                f"ما لقيت '{query}' في مخزوننا يا غالي. "
                "هل تقدر تعطيني وصفاً أوضح للمنتج اللي تدور عليه؟"
            ),
            "egyptian": (
                f"ما لقيتش '{query}' عندنا يا باشا. "
                "ممكن توضح أكتر عايز إيه بالظبط؟"
            ),
            "emirati": (
                f"ما لقيت '{query}' عندنا. "
                "ممكن توضح أكثر وش تبغى؟"
            ),
        }
    return messages.get(dialect, messages["saudi"])


def format_greeting(dialect: str) -> str:
    """Return a dialect-appropriate greeting."""
    greetings = {
        "saudi": "أهلاً وسهلاً يا غالي! أنا دكان إيجنت، كيف أقدر أخدمك اليوم؟",
        "egyptian": "أهلاً يا باشا! أنا دكان إيجنت، إزيك؟ أقدر أساعدك بإيه؟",
        "emirati": "هلا والله! أنا دكان إيجنت. شو اللي تبغاه اليوم؟",
    }
    return greetings.get(dialect, greetings["saudi"])


# ── New intent formatters ─────────────────────────────────────────────────────

def format_availability_check(
    dialect: str,
    product_data: dict[str, Any],
) -> str:
    """
    Format an availability-check response (is this item in stock?).

    Args:
        dialect: Dialect key.
        product_data: Dict with product_name_ar, stock_quantity.

    Returns:
        Localised availability response.
    """
    name  = product_data.get("product_name_ar", "المنتج")
    stock = int(product_data.get("stock_quantity", 0))

    if stock <= 0:
        messages = {
            "saudi": f"للأسف {name} ما عنده كمية الحين يا غالي. خبرني تبغى نتصل فيك لما يرجع؟",
            "egyptian": f"للأسف {name} خلص دلوقتي يا باشا. تحب نبلغك لما يتوفر؟",
            "emirati": f"للأسف {name} خلص الحين. تبغى نخبرك لما يرجع؟",
        }
    elif stock <= 5:
        messages = {
            "saudi": f"تنبيه: {name} متوفر بس باقي {stock} قطع فقط يا غالي، اطلب بسرعة!",
            "egyptian": f"تنبيه: {name} موجود بس باقي {stock} قطع بس يا باشا، اطلب دلوقتي!",
            "emirati": f"تنبيه: {name} موجود بس باقي {stock} قطع، اطلب عقب ما تتفكر!",
        }
    else:
        messages = {
            "saudi": f"أبشر! {name} متوفر وعندنا {stock} قطعة جاهزة.",
            "egyptian": f"ماشي! {name} موجود وعندنا {stock} قطعة.",
            "emirati": f"هيه! {name} موجود وعندنا {stock} قطعة.",
        }
    return messages.get(dialect, messages["saudi"])


def format_complaint(
    dialect: str,
    product_name: str | None = None,
) -> str:
    """
    Format a complaint acknowledgement response.

    Args:
        dialect: Dialect key.
        product_name: Optional product the complaint is about.

    Returns:
        Localised complaint response.
    """
    about = f" بخصوص {product_name}" if product_name else ""

    messages = {
        "saudi": (
            f"آسفين جداً{about} يا غالي. "
            "وصلتنا شكواك وراح نتواصل معك في أقرب وقت لحل المشكلة. "
            "رقم الشكوى: #DK-" + _gen_ticket()
        ),
        "egyptian": (
            f"آسفين جداً{about} يا باشا. "
            "استقبلنا شكواك وهنتواصل معاك في أقرب وقت. "
            "رقم الشكوى: #DK-" + _gen_ticket()
        ),
        "emirati": (
            f"آسفين{about}. "
            "وصلتنا شكواتك وراح نتواصل معك قريباً. "
            "رقم الشكوى: #DK-" + _gen_ticket()
        ),
    }
    return messages.get(dialect, messages["saudi"])


def format_return_request(
    dialect: str,
    product_name: str | None = None,
) -> str:
    """
    Format a return-request response.

    Args:
        dialect: Dialect key.
        product_name: Optional product name to return.

    Returns:
        Localised return-request response.
    """
    about = f" {product_name}" if product_name else ""

    messages = {
        "saudi": (
            f"تفضل، سياسة الإرجاع لـ{about}: "
            "تقدر ترجع المنتج خلال 14 يوم من الاستلام بشرط يكون بحالته الأصلية. "
            "راسلنا على support@dukan.ai مع رقم طلبك."
        ),
        "egyptian": (
            f"تمام، سياسة الإرجاع بتاعتنا لـ{about}: "
            "تقدر ترجع الحاجة في خلال 14 يوم من الاستلام وهي في حالتها. "
            "ابعت على support@dukan.ai مع رقم طلبك."
        ),
        "emirati": (
            f"طيب، سياسة الإرجاع لـ{about}: "
            "تقدر ترجع المنتج خلال 14 يوم من الاستلام. "
            "تواصل معنا على support@dukan.ai مع رقم الطلب."
        ),
    }
    return messages.get(dialect, messages["saudi"])


def format_product_recommendation(
    dialect: str,
    products: list[dict[str, Any]],
) -> str:
    """
    Format a product recommendation response based on available catalog.

    Args:
        dialect: Dialect key.
        products: List of product dicts (top picks from inventory).

    Returns:
        Localised recommendation response.
    """
    if not products:
        no_rec = {
            "saudi": "ما عندي توصية محددة الحين يا غالي، لكن تقدر تتصفح كتالوجنا.",
            "egyptian": "مش قادر أوصي بحاجة محددة دلوقتي يا باشا.",
            "emirati": "ما عندي توصية محددة الحين، بس تقدر تشوف كتالوجنا.",
        }
        return no_rec.get(dialect, no_rec["saudi"])

    picks = ", ".join(
        f"{p['product_name_ar']} ({p['price_sar']:.0f} ريال)"
        for p in products[:3]
    )

    messages = {
        "saudi": f"أبشر! أنصحك بهذي المنتجات: {picks}. كلها عندنا وبأسعار ممتازة!",
        "egyptian": f"ماشي! أنا بنصحك بالمنتجات دي: {picks}. كلهم موجودين بأسعار كويسة!",
        "emirati": f"هيه! أنصحك بهذي: {picks}. كلها موجودة بأسعار زينة!",
    }
    return messages.get(dialect, messages["saudi"])


def format_upsell(
    dialect: str,
    current_product: str | None,
    upsell_products: list[dict[str, Any]],
) -> str:
    """
    Format an upsell suggestion when a customer asks for a better version.

    Args:
        dialect: Dialect key.
        current_product: Product the customer is currently considering.
        upsell_products: Higher-priced / premium alternatives from inventory.

    Returns:
        Localised upsell response.
    """
    if not upsell_products:
        similar = {
            "saudi": "ما عندنا نسخة أغلى من هذا المنتج حالياً يا غالي.",
            "egyptian": "ما عندناش نسخة أغلى من دي دلوقتي يا باشا.",
            "emirati": "ما عندنا نسخة أغلى من هذا الحين.",
        }
        return similar.get(dialect, similar["saudi"])

    about = f" عن {current_product}" if current_product else ""
    picks = ", ".join(
        f"{p['product_name_ar']} ({p['price_sar']:.0f} ريال)"
        for p in upsell_products[:2]
    )

    messages = {
        "saudi": (
            f"أبشر! بدل{about}، عندنا خيارات أفضل: {picks}. "
            "جودة أعلى وسعر مناسب!"
        ),
        "egyptian": (
            f"ماشي! بدل{about}، عندنا خيارات أحسن: {picks}. "
            "جودة أحسن بسعر كويس!"
        ),
        "emirati": (
            f"هيه! بدل{about}، عندنا خيارات أفضل: {picks}. "
            "جودة عالية بسعر مناسب!"
        ),
    }
    return messages.get(dialect, messages["saudi"])


def format_clarification_request(dialect: str, query: str) -> str:
    """
    Format a clarifying question when the agent cannot understand the request.

    Args:
        dialect: Dialect key.
        query: The original (failed) query.

    Returns:
        Localised clarification-request string.
    """
    messages = {
        "saudi": (
            f"ما فهمت طلبك '{query}' بشكل كامل يا غالي. "
            "ممكن توضح: تبغى تعرف السعر، توفر المنتج، أو تطلب؟"
        ),
        "egyptian": (
            f"مش فاهم طلبك '{query}' تماماً يا باشا. "
            "ممكن توضح: عايز تعرف السعر، التوفر، ولا تطلب؟"
        ),
        "emirati": (
            f"ما فهمت طلبك '{query}' بالكامل. "
            "ممكن توضح: تبغى تعرف السعر، توفر المنتج، أو تطلب؟"
        ),
    }
    return messages.get(dialect, messages["saudi"])


# ── Helpers ───────────────────────────────────────────────────────────────────

def _gen_ticket() -> str:
    """Generate a simple pseudo-random ticket number."""
    import random
    return str(random.randint(10000, 99999))
