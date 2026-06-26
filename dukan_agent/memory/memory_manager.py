"""
MemoryManager — high-level interface for DukanAgent's long-term memory.

Combines conversation history + user preferences into a single object
consumed by the GatekeeperAgent on every turn.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

from dukan_agent.memory.database import init_db
from dukan_agent.memory.conversation_store import (
    save_turn,
    get_recent_history,
    get_cross_session_summary,
    count_sessions,
)
from dukan_agent.memory.preference_store import (
    get_all_preferences,
    set_preference,
    get_preference,
    get_frequent_products,
    get_recent_products,
    record_product_interaction,
    increment_interaction_count,
    PREF_DIALECT,
    PREF_CITY,
    PREF_LAST_PRODUCT_AR,
    PREF_FIRST_SEEN,
)


@dataclass
class UserContext:
    """
    Snapshot of everything the agent knows about a user before processing a message.

    Built by MemoryManager.load_context() and injected into the Gatekeeper's prompt.
    """

    user_id: str
    session_id: str

    # Persistent preferences
    preferred_dialect: str | None = None
    preferred_city: str | None = None
    last_product_ar: str | None = None

    # History
    is_returning_user: bool = False
    session_count: int = 0
    recent_products: list[dict[str, Any]] = field(default_factory=list)
    frequent_products: list[dict[str, Any]] = field(default_factory=list)
    recent_turns: list[dict[str, Any]] = field(default_factory=list)

    # Proactive suggestions built from history
    suggestions: list[str] = field(default_factory=list)

    def to_system_context_block(self, dialect: str = "saudi") -> str:
        """
        Render the memory context as a compact Arabic text block for injection
        into the LLM system prompt.

        Args:
            dialect: Current session dialect for localised phrasing.

        Returns:
            Multi-line string summarising what the agent remembers about this user.
        """
        if not self.is_returning_user:
            return ""  # No history — don't pollute the prompt

        lines = ["[ذاكرة المستخدم]"]

        if self.session_count > 1:
            lines.append(f"- عدد الجلسات السابقة: {self.session_count - 1}")

        if self.preferred_dialect:
            lines.append(f"- اللهجة المفضلة: {self.preferred_dialect}")

        if self.preferred_city:
            lines.append(f"- مدينة التوصيل المعتادة: {self.preferred_city}")

        if self.last_product_ar:
            lines.append(f"- آخر منتج استفسر عنه: {self.last_product_ar}")

        if self.frequent_products:
            names = ", ".join(p["product_name_ar"] for p in self.frequent_products[:3])
            lines.append(f"- المنتجات الأكثر طلباً: {names}")

        if self.suggestions:
            lines.append("- اقتراحات استباقية:")
            for s in self.suggestions:
                lines.append(f"  • {s}")

        return "\n".join(lines)

    def build_proactive_greeting(self, dialect: str = "saudi") -> str | None:
        """
        Build a proactive memory-based greeting for returning users.

        Returns None for first-time users or when there's nothing meaningful to recall.

        Args:
            dialect: Current dialect for phrasing.

        Returns:
            Optional greeting string that references past activity.
        """
        if not self.is_returning_user:
            return None

        parts = []

        # Dialect-aware opener
        openers = {
            "saudi": "أهلاً وسهلاً يا غالي! يسعدني أشوفك مجدداً.",
            "egyptian": "أهلاً يا باشا! يسعدني أشوفك تاني.",
            "emirati": "هلا والله! يسعدني أشوفك مجدد.",
        }
        parts.append(openers.get(dialect, openers["saudi"]))

        # Reference last product
        if self.last_product_ar:
            product_refs = {
                "saudi": f"المرة اللي فاتت كنت تسأل عن {self.last_product_ar}.",
                "egyptian": f"المرة اللي فاتت كنت بتسأل عن {self.last_product_ar}.",
                "emirati": f"آخر مرة كنت تسأل عن {self.last_product_ar}.",
            }
            parts.append(product_refs.get(dialect, product_refs["saudi"]))

        # Suggest same product + city if both are known
        if self.last_product_ar and self.preferred_city:
            suggest = {
                "saudi": f"هل تبغى نفس الشيء وتوصله لـ{self.preferred_city}؟",
                "egyptian": f"عايز نفس الحاجة توصل للـ{self.preferred_city}؟",
                "emirati": f"تبغى نفس الشيء يوصل لـ{self.preferred_city}؟",
            }
            parts.append(suggest.get(dialect, suggest["saudi"]))

        return " ".join(parts) if len(parts) > 1 else None


class MemoryManager:
    """
    Manages long-term memory for a single user across sessions.

    Each user is identified by `user_id`. If the calling code doesn't have
    a stable ID (e.g., CLI demo), pass a fixed string like "demo_user".
    """

    def __init__(self, user_id: str, session_id: str | None = None) -> None:
        """
        Initialise the manager and ensure the DB schema exists.

        Args:
            user_id: Unique identifier for the customer.
            session_id: Current session ID. Auto-generated if not provided.
        """
        init_db()
        self.user_id = user_id
        self.session_id = session_id or str(uuid.uuid4())

        # Mark first-seen if new user
        if not get_preference(user_id, PREF_FIRST_SEEN):
            from datetime import datetime
            set_preference(user_id, PREF_FIRST_SEEN, datetime.utcnow().isoformat())

    # ------------------------------------------------------------------
    # Context loading
    # ------------------------------------------------------------------

    def load_context(self) -> UserContext:
        """
        Load a full UserContext snapshot for the current user.

        This is called at the start of each message processing cycle.

        Returns:
            Populated UserContext with preferences, history, and suggestions.
        """
        prefs = get_all_preferences(self.user_id)
        sessions = count_sessions(self.user_id)
        recent_products = get_recent_products(self.user_id, limit=5)
        frequent_products = get_frequent_products(self.user_id, limit=3)
        recent_turns = get_recent_history(self.user_id, limit=8)

        # Build proactive suggestions
        suggestions: list[str] = []
        last_product_ar = prefs.get(PREF_LAST_PRODUCT_AR)
        preferred_city = prefs.get(PREF_CITY)

        if last_product_ar and preferred_city:
            suggestions.append(
                f"يمكنك الاستفسار مجدداً عن {last_product_ar} وتوصيله لـ{preferred_city}"
            )
        elif last_product_ar:
            suggestions.append(f"يمكنك الاستفسار مجدداً عن {last_product_ar}")

        if frequent_products and len(frequent_products) > 1:
            top = frequent_products[0]["product_name_ar"]
            suggestions.append(f"المنتج الأكثر طلباً منك: {top}")

        return UserContext(
            user_id=self.user_id,
            session_id=self.session_id,
            preferred_dialect=prefs.get(PREF_DIALECT),
            preferred_city=preferred_city,
            last_product_ar=last_product_ar,
            is_returning_user=sessions > 0,
            session_count=sessions + 1,  # include current session
            recent_products=recent_products,
            frequent_products=frequent_products,
            recent_turns=recent_turns,
            suggestions=suggestions,
        )

    # ------------------------------------------------------------------
    # Saving
    # ------------------------------------------------------------------

    def save_user_turn(
        self,
        content: str,
        dialect: str | None = None,
        intent: str | None = None,
    ) -> None:
        """Save a user message turn to conversation history (PII already masked)."""
        save_turn(
            user_id=self.user_id,
            session_id=self.session_id,
            role="user",
            content=content,
            dialect=dialect,
            intent=intent,
        )
        increment_interaction_count(self.user_id)

    def save_assistant_turn(
        self,
        content: str,
        dialect: str | None = None,
    ) -> None:
        """Save an assistant response turn to conversation history."""
        save_turn(
            user_id=self.user_id,
            session_id=self.session_id,
            role="assistant",
            content=content,
            dialect=dialect,
        )

    def update_dialect_preference(self, dialect: str) -> None:
        """Persist the user's preferred dialect."""
        set_preference(self.user_id, PREF_DIALECT, dialect)

    def record_product(
        self,
        product_name_ar: str,
        product_name_en: str | None = None,
        price_sar: float | None = None,
        city: str | None = None,
        interaction: str = "inquiry",
        dialect: str | None = None,
    ) -> None:
        """
        Log a product interaction and update last-product preference.

        Args:
            product_name_ar: Arabic product name.
            product_name_en: English product name (optional).
            price_sar: Price in SAR.
            city: Destination city.
            interaction: "inquiry" | "purchase_request" | "viewed".
            dialect: Active dialect.
        """
        record_product_interaction(
            user_id=self.user_id,
            product_name_ar=product_name_ar,
            product_name_en=product_name_en,
            price_sar=price_sar,
            city=city,
            interaction=interaction,
            dialect=dialect,
        )
