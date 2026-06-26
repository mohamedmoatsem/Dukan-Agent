"""
Tests for the long-term memory module.
All tests use an in-memory SQLite DB (temp file) so they don't pollute production data.
"""

import sys
import os
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

# Redirect the DB to a temp file before any memory imports
_TMP_DB = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_TMP_DB_PATH = Path(_TMP_DB.name)
_TMP_DB.close()


def _patch_db_path():
    """Patch database._DB_PATH to the temp file for all tests."""
    import dukan_agent.memory.database as db_module
    db_module._DB_PATH = _TMP_DB_PATH
    return db_module


_patch_db_path()

from dukan_agent.memory.database import init_db, get_connection
from dukan_agent.memory.conversation_store import (
    save_turn,
    get_recent_history,
    count_sessions,
    get_cross_session_summary,
)
from dukan_agent.memory.preference_store import (
    set_preference,
    get_preference,
    get_all_preferences,
    record_product_interaction,
    get_frequent_products,
    get_recent_products,
    increment_interaction_count,
    PREF_DIALECT,
    PREF_CITY,
    PREF_LAST_PRODUCT_AR,
)
from dukan_agent.memory.memory_manager import MemoryManager, UserContext


class TestDatabase(unittest.TestCase):
    """Verify schema initialisation."""

    def setUp(self):
        init_db()

    def test_init_db_creates_tables(self):
        with get_connection() as conn:
            tables = {
                row[0]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
        self.assertIn("conversations", tables)
        self.assertIn("user_preferences", tables)
        self.assertIn("product_interactions", tables)

    def test_init_db_is_idempotent(self):
        """Calling init_db twice must not raise."""
        init_db()
        init_db()


class TestConversationStore(unittest.TestCase):
    """Tests for conversation history persistence."""

    def setUp(self):
        init_db()
        # Clear tables for isolation
        with get_connection() as conn:
            conn.execute("DELETE FROM conversations")

    def test_save_and_retrieve_turn(self):
        save_turn("u1", "s1", "user", "مرحبا", dialect="saudi", intent="greeting")
        history = get_recent_history("u1")
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["role"], "user")
        self.assertEqual(history[0]["content"], "مرحبا")
        self.assertEqual(history[0]["dialect"], "saudi")

    def test_history_ordered_oldest_first(self):
        save_turn("u2", "s1", "user", "رسالة 1")
        save_turn("u2", "s1", "assistant", "رد 1")
        save_turn("u2", "s1", "user", "رسالة 2")

        history = get_recent_history("u2")
        self.assertEqual(history[0]["content"], "رسالة 1")
        self.assertEqual(history[-1]["content"], "رسالة 2")

    def test_limit_is_respected(self):
        for i in range(15):
            save_turn("u3", "s1", "user", f"msg {i}")
        history = get_recent_history("u3", limit=5)
        self.assertEqual(len(history), 5)

    def test_session_filter(self):
        save_turn("u4", "session-A", "user", "في الجلسة أ")
        save_turn("u4", "session-B", "user", "في الجلسة ب")

        history_a = get_recent_history("u4", session_id="session-A")
        self.assertEqual(len(history_a), 1)
        self.assertEqual(history_a[0]["content"], "في الجلسة أ")

    def test_count_sessions(self):
        save_turn("u5", "s-x", "user", "hi")
        save_turn("u5", "s-y", "user", "hello")
        self.assertEqual(count_sessions("u5"), 2)

    def test_cross_session_summary_user_only(self):
        save_turn("u6", "s1", "user", "سؤال المستخدم")
        save_turn("u6", "s1", "assistant", "رد الوكيل")
        summary = get_cross_session_summary("u6")
        # Only user turns
        self.assertTrue(all(t["role"] == "user" for t in summary))


class TestPreferenceStore(unittest.TestCase):
    """Tests for user preference storage."""

    def setUp(self):
        init_db()
        with get_connection() as conn:
            conn.execute("DELETE FROM user_preferences")
            conn.execute("DELETE FROM product_interactions")

    def test_set_and_get_preference(self):
        set_preference("p1", PREF_DIALECT, "egyptian")
        val = get_preference("p1", PREF_DIALECT)
        self.assertEqual(val, "egyptian")

    def test_upsert_overwrites_old_value(self):
        set_preference("p2", PREF_CITY, "القاهرة")
        set_preference("p2", PREF_CITY, "الرياض")
        self.assertEqual(get_preference("p2", PREF_CITY), "الرياض")

    def test_missing_key_returns_none(self):
        self.assertIsNone(get_preference("p3", "nonexistent_key"))

    def test_get_all_preferences(self):
        set_preference("p4", PREF_DIALECT, "saudi")
        set_preference("p4", PREF_CITY, "جدة")
        prefs = get_all_preferences("p4")
        self.assertEqual(prefs[PREF_DIALECT], "saudi")
        self.assertEqual(prefs[PREF_CITY], "جدة")

    def test_increment_interaction_count(self):
        count1 = increment_interaction_count("p5")
        count2 = increment_interaction_count("p5")
        self.assertEqual(count1, 1)
        self.assertEqual(count2, 2)

    def test_record_product_interaction(self):
        record_product_interaction(
            user_id="p6",
            product_name_ar="تيشيرت أبيض",
            product_name_en="White T-Shirt",
            price_sar=79.0,
            city="الرياض",
            interaction="inquiry",
            dialect="saudi",
        )
        recent = get_recent_products("p6")
        self.assertEqual(len(recent), 1)
        self.assertEqual(recent[0]["product_name_ar"], "تيشيرت أبيض")

    def test_frequent_products_sorted_by_count(self):
        for _ in range(3):
            record_product_interaction("p7", "تيشيرت أبيض", "White T-Shirt", 79, None, "inquiry", "saudi")
        for _ in range(1):
            record_product_interaction("p7", "جينز أزرق", "Blue Jeans", 199, None, "inquiry", "saudi")

        frequent = get_frequent_products("p7")
        self.assertEqual(frequent[0]["product_name_ar"], "تيشيرت أبيض")
        self.assertGreater(frequent[0]["cnt"], frequent[1]["cnt"])

    def test_record_product_updates_last_product_pref(self):
        record_product_interaction(
            "p8", "عطر عود", "Oud Perfume", 249, "دبي", "inquiry", "emirati"
        )
        self.assertEqual(get_preference("p8", PREF_LAST_PRODUCT_AR), "عطر عود")
        self.assertEqual(get_preference("p8", PREF_CITY), "دبي")


class TestMemoryManager(unittest.TestCase):
    """Tests for the high-level MemoryManager interface."""

    def setUp(self):
        init_db()
        with get_connection() as conn:
            conn.execute("DELETE FROM conversations")
            conn.execute("DELETE FROM user_preferences")
            conn.execute("DELETE FROM product_interactions")

    def test_new_user_not_returning(self):
        mgr = MemoryManager(user_id="new_user_1", session_id="s1")
        ctx = mgr.load_context()
        # is_returning_user is False when no conversation history exists yet
        self.assertFalse(ctx.is_returning_user)

    def test_returning_user_detected_after_session(self):
        mgr = MemoryManager(user_id="ret_user_1", session_id="s1")
        mgr.save_user_turn("مرحبا", dialect="saudi")
        # Second manager instance same user, new session
        mgr2 = MemoryManager(user_id="ret_user_1", session_id="s2")
        ctx = mgr2.load_context()
        self.assertTrue(ctx.is_returning_user)

    def test_dialect_preference_persisted(self):
        mgr = MemoryManager(user_id="dial_user", session_id="s1")
        mgr.update_dialect_preference("egyptian")
        ctx = mgr.load_context()
        self.assertEqual(ctx.preferred_dialect, "egyptian")

    def test_city_populated_from_product_record(self):
        mgr = MemoryManager(user_id="city_user", session_id="s1")
        mgr.record_product("جينز أزرق", city="القاهرة", interaction="inquiry")
        ctx = mgr.load_context()
        self.assertEqual(ctx.preferred_city, "القاهرة")

    def test_proactive_greeting_for_returning_user(self):
        mgr = MemoryManager(user_id="greet_user", session_id="s1")
        mgr.save_user_turn("مرحبا")
        mgr.record_product("تيشيرت أبيض", city="الرياض", interaction="inquiry")
        mgr.update_dialect_preference("saudi")

        mgr2 = MemoryManager(user_id="greet_user", session_id="s2")
        ctx = mgr2.load_context()
        greeting = ctx.build_proactive_greeting(dialect="saudi")
        self.assertIsNotNone(greeting)
        self.assertIn("تيشيرت أبيض", greeting)
        self.assertIn("الرياض", greeting)

    def test_no_proactive_greeting_for_new_user(self):
        mgr = MemoryManager(user_id="brand_new_user_xyz", session_id="s1")
        ctx = mgr.load_context()
        greeting = ctx.build_proactive_greeting(dialect="saudi")
        self.assertIsNone(greeting)

    def test_system_context_block_empty_for_new_user(self):
        mgr = MemoryManager(user_id="block_new_user", session_id="s1")
        ctx = mgr.load_context()
        block = ctx.to_system_context_block()
        self.assertEqual(block, "")

    def test_system_context_block_populated_for_returning_user(self):
        mgr = MemoryManager(user_id="block_ret_user", session_id="s1")
        mgr.save_user_turn("سؤال")
        mgr.record_product("عباية سوداء", city="جدة", interaction="inquiry")
        mgr.update_dialect_preference("saudi")

        mgr2 = MemoryManager(user_id="block_ret_user", session_id="s2")
        ctx = mgr2.load_context()
        block = ctx.to_system_context_block()
        self.assertIn("عباية سوداء", block)
        self.assertIn("جدة", block)


if __name__ == "__main__":
    # Clean up temp DB on exit
    import atexit
    atexit.register(lambda: _TMP_DB_PATH.unlink(missing_ok=True))
    unittest.main(verbosity=2)
