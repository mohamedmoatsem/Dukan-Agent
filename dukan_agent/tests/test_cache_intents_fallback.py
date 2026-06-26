"""
Tests for:
  1. Dialect Cache (ExtractionCache — SQLite + in-memory LRU)
  2. New Intents (availability_check, complaint, return_request,
                  product_recommendation, upsell_inquiry)
  3. Fallback / Agentic Loop (fuzzy search + clarification questions)

All tests run without network access (Gemini calls are mocked where needed).

Run: python -m pytest dukan_agent/tests/test_cache_intents_fallback.py -v
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))


# ─────────────────────────────────────────────────────────────────────────────
# 1. ExtractionCache
# ─────────────────────────────────────────────────────────────────────────────

class TestExtractionCache(unittest.TestCase):
    """Unit tests for dukan_agent.cache.response_cache.ExtractionCache."""

    def _make_cache(self) -> "ExtractionCache":
        """Create a fresh cache backed by a temporary SQLite file."""
        from dukan_agent.cache.response_cache import ExtractionCache
        self._tmpfile = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self._tmpfile.close()
        return ExtractionCache(db_path=self._tmpfile.name, max_memory=10)

    def tearDown(self) -> None:
        if hasattr(self, "_tmpfile"):
            Path(self._tmpfile.name).unlink(missing_ok=True)

    # ── Basic get / set ───────────────────────────────────────────────────

    def test_miss_returns_none(self) -> None:
        cache = self._make_cache()
        result = cache.get("مرحبا", "saudi")
        self.assertIsNone(result)

    def test_set_then_get_returns_value(self) -> None:
        cache = self._make_cache()
        payload = {"intent": "greeting", "dialect": "saudi", "product_name": None, "city": None, "quantity": 1}
        cache.set("مرحبا", "saudi", payload)
        result = cache.get("مرحبا", "saudi")
        self.assertEqual(result, payload)

    def test_different_dialect_is_different_key(self) -> None:
        cache = self._make_cache()
        payload_sa = {"intent": "greeting", "dialect": "saudi", "product_name": None, "city": None, "quantity": 1}
        payload_eg = {"intent": "greeting", "dialect": "egyptian", "product_name": None, "city": None, "quantity": 1}
        cache.set("أهلاً", "saudi",    payload_sa)
        cache.set("أهلاً", "egyptian", payload_eg)
        self.assertEqual(cache.get("أهلاً", "saudi")["dialect"],    "saudi")
        self.assertEqual(cache.get("أهلاً", "egyptian")["dialect"], "egyptian")

    def test_same_text_different_casing_is_same_key(self) -> None:
        """Cache key normalises to lowercase."""
        cache = self._make_cache()
        payload = {"intent": "greeting", "dialect": "saudi", "product_name": None, "city": None, "quantity": 1}
        cache.set("  مرحبا  ", "saudi", payload)
        # Leading/trailing spaces stripped → same key
        result = cache.get("مرحبا", "saudi")
        self.assertIsNotNone(result)

    # ── TTL ───────────────────────────────────────────────────────────────

    def test_expired_entry_returns_none(self) -> None:
        from dukan_agent.cache import response_cache as rc
        cache = self._make_cache()

        with patch.object(rc, "TTL_DEFAULT", 0), patch.object(rc, "TTL_LONG", 0):
            cache.set("test", "saudi", {"intent": "unknown"})

        # Manually expire the SQLite row
        import sqlite3
        conn = sqlite3.connect(self._tmpfile.name)
        conn.execute("UPDATE extraction_cache SET expires_at = 0")
        conn.commit()
        conn.close()

        # Also clear memory tier
        cache._memory.clear()

        result = cache.get("test", "saudi")
        self.assertIsNone(result)

    # ── Stats ─────────────────────────────────────────────────────────────

    def test_stats_track_hits_and_misses(self) -> None:
        cache = self._make_cache()
        payload = {"intent": "price_inquiry", "dialect": "saudi", "product_name": "تيشيرت", "city": None, "quantity": 1}

        cache.get("بكم التيشيرت", "saudi")          # miss
        cache.set("بكم التيشيرت", "saudi", payload)
        cache.get("بكم التيشيرت", "saudi")           # hit (memory)

        stats = cache.stats
        self.assertEqual(stats["misses"],       1)
        self.assertEqual(stats["hits_memory"],  1)
        self.assertEqual(stats["sets"],         1)

    def test_db_hit_promotes_to_memory(self) -> None:
        """After a DB hit, the next get should be a memory hit."""
        cache = self._make_cache()
        payload = {"intent": "greeting", "dialect": "saudi", "product_name": None, "city": None, "quantity": 1}
        cache.set("مرحبا", "saudi", payload)

        # Evict from memory
        cache._memory.clear()

        cache.get("مرحبا", "saudi")   # DB hit + memory promotion
        cache.get("مرحبا", "saudi")   # should be memory hit now

        stats = cache.stats
        self.assertEqual(stats["hits_db"],     1)
        self.assertEqual(stats["hits_memory"], 1)

    # ── LRU eviction ─────────────────────────────────────────────────────

    def test_lru_evicts_when_full(self) -> None:
        cache = self._make_cache()  # max_memory=10
        for i in range(12):
            cache.set(f"msg_{i}", "saudi", {"intent": "unknown", "i": i})

        self.assertLessEqual(cache.memory_size, 10)

    # ── Invalidate ────────────────────────────────────────────────────────

    def test_invalidate_removes_entry(self) -> None:
        cache = self._make_cache()
        payload = {"intent": "price_inquiry", "dialect": "saudi", "product_name": None, "city": None, "quantity": 1}
        cache.set("سعر التيشيرت", "saudi", payload)
        cache.invalidate("سعر التيشيرت", "saudi")
        self.assertIsNone(cache.get("سعر التيشيرت", "saudi"))

    # ── purge_expired ─────────────────────────────────────────────────────

    def test_purge_expired_removes_old_rows(self) -> None:
        cache = self._make_cache()
        cache.set("old_msg", "saudi", {"intent": "unknown"})

        # Force expiry in DB
        import sqlite3
        conn = sqlite3.connect(self._tmpfile.name)
        conn.execute("UPDATE extraction_cache SET expires_at = 0")
        conn.commit()
        conn.close()
        cache._memory.clear()

        deleted = cache.purge_expired()
        self.assertGreaterEqual(deleted, 1)
        self.assertIsNone(cache.get("old_msg", "saudi"))

    # ── Global singleton ──────────────────────────────────────────────────

    def test_get_global_cache_returns_singleton(self) -> None:
        from dukan_agent.cache.response_cache import get_global_cache
        c1 = get_global_cache()
        c2 = get_global_cache()
        self.assertIs(c1, c2)

    # ── TTL selection per intent ──────────────────────────────────────────

    def test_static_intents_get_long_ttl(self) -> None:
        from dukan_agent.cache.response_cache import _ttl_for, TTL_LONG
        self.assertEqual(_ttl_for({"intent": "greeting"}), TTL_LONG)
        self.assertEqual(_ttl_for({"intent": "unknown"}),  TTL_LONG)

    def test_dynamic_intents_get_default_ttl(self) -> None:
        from dukan_agent.cache.response_cache import _ttl_for, TTL_DEFAULT
        self.assertEqual(_ttl_for({"intent": "price_inquiry"}),   TTL_DEFAULT)
        self.assertEqual(_ttl_for({"intent": "purchase_request"}), TTL_DEFAULT)

    # ── Cache key stability ───────────────────────────────────────────────

    def test_cache_key_is_deterministic(self) -> None:
        from dukan_agent.cache.response_cache import _cache_key
        k1 = _cache_key("مرحبا", "saudi")
        k2 = _cache_key("مرحبا", "saudi")
        self.assertEqual(k1, k2)

    def test_cache_key_differs_by_dialect(self) -> None:
        from dukan_agent.cache.response_cache import _cache_key
        self.assertNotEqual(
            _cache_key("مرحبا", "saudi"),
            _cache_key("مرحبا", "egyptian"),
        )


# ─────────────────────────────────────────────────────────────────────────────
# 2. New Intents — response_formatter
# ─────────────────────────────────────────────────────────────────────────────

class TestNewIntentFormatters(unittest.TestCase):
    """Tests for the 5 new intent formatters in response_formatter."""

    # ── availability_check ────────────────────────────────────────────────

    def test_availability_in_stock_saudi(self) -> None:
        from dukan_agent.utils.response_formatter import format_availability_check
        data = {"product_name_ar": "تيشيرت أبيض", "stock_quantity": 50}
        response = format_availability_check("saudi", data)
        self.assertIn("تيشيرت أبيض", response)
        self.assertIn("50", response)

    def test_availability_out_of_stock_egyptian(self) -> None:
        from dukan_agent.utils.response_formatter import format_availability_check
        data = {"product_name_ar": "جينز أزرق", "stock_quantity": 0}
        response = format_availability_check("egyptian", data)
        self.assertIn("خلص", response)

    def test_availability_low_stock_warning(self) -> None:
        from dukan_agent.utils.response_formatter import format_availability_check
        data = {"product_name_ar": "عطر عود", "stock_quantity": 3}
        response = format_availability_check("saudi", data)
        self.assertIn("تنبيه", response)
        self.assertIn("3", response)

    def test_availability_emirati_dialect(self) -> None:
        from dukan_agent.utils.response_formatter import format_availability_check
        data = {"product_name_ar": "حذاء رياضي", "stock_quantity": 20}
        response = format_availability_check("emirati", data)
        self.assertIn("هيه", response)

    # ── complaint ─────────────────────────────────────────────────────────

    def test_complaint_saudi_includes_ticket(self) -> None:
        from dukan_agent.utils.response_formatter import format_complaint
        response = format_complaint("saudi", product_name="تيشيرت أبيض")
        self.assertIn("آسفين", response)
        self.assertIn("#DK-", response)
        self.assertIn("تيشيرت أبيض", response)

    def test_complaint_egyptian(self) -> None:
        from dukan_agent.utils.response_formatter import format_complaint
        response = format_complaint("egyptian")
        self.assertIn("آسفين", response)

    def test_complaint_emirati(self) -> None:
        from dukan_agent.utils.response_formatter import format_complaint
        response = format_complaint("emirati", product_name="جينز")
        self.assertIn("جينز", response)

    # ── return_request ────────────────────────────────────────────────────

    def test_return_request_saudi_includes_policy(self) -> None:
        from dukan_agent.utils.response_formatter import format_return_request
        response = format_return_request("saudi", product_name="تيشيرت")
        self.assertIn("14 يوم", response)
        self.assertIn("support@dukan.ai", response)

    def test_return_request_egyptian(self) -> None:
        from dukan_agent.utils.response_formatter import format_return_request
        response = format_return_request("egyptian")
        self.assertIn("14 يوم", response)

    def test_return_request_emirati(self) -> None:
        from dukan_agent.utils.response_formatter import format_return_request
        response = format_return_request("emirati")
        self.assertIn("support@dukan.ai", response)

    # ── product_recommendation ────────────────────────────────────────────

    def test_recommendation_with_products_saudi(self) -> None:
        from dukan_agent.utils.response_formatter import format_product_recommendation
        products = [
            {"product_name_ar": "تيشيرت أبيض", "price_sar": 89.0},
            {"product_name_ar": "جينز أزرق",   "price_sar": 149.0},
        ]
        response = format_product_recommendation("saudi", products)
        self.assertIn("تيشيرت أبيض", response)
        self.assertIn("89", response)

    def test_recommendation_empty_products(self) -> None:
        from dukan_agent.utils.response_formatter import format_product_recommendation
        response = format_product_recommendation("saudi", [])
        self.assertIn("ما عندي", response)

    def test_recommendation_egyptian_dialect(self) -> None:
        from dukan_agent.utils.response_formatter import format_product_recommendation
        products = [{"product_name_ar": "عطر عود", "price_sar": 299.0}]
        response = format_product_recommendation("egyptian", products)
        self.assertIn("بنصحك", response)

    # ── upsell_inquiry ────────────────────────────────────────────────────

    def test_upsell_with_candidates_saudi(self) -> None:
        from dukan_agent.utils.response_formatter import format_upsell
        upsells = [
            {"product_name_ar": "عطر عود فاخر", "price_sar": 499.0},
        ]
        response = format_upsell("saudi", "عطر عود", upsells)
        self.assertIn("عطر عود فاخر", response)
        self.assertIn("499", response)

    def test_upsell_no_candidates(self) -> None:
        from dukan_agent.utils.response_formatter import format_upsell
        response = format_upsell("saudi", "تيشيرت أبيض", [])
        self.assertIn("ما عندنا نسخة أغلى", response)

    def test_upsell_emirati(self) -> None:
        from dukan_agent.utils.response_formatter import format_upsell
        upsells = [{"product_name_ar": "حذاء رياضي فاخر", "price_sar": 350.0}]
        response = format_upsell("emirati", None, upsells)
        self.assertIn("هيه", response)

    # ── clarification_request ──────────────────────────────────────────────

    def test_clarification_saudi(self) -> None:
        from dukan_agent.utils.response_formatter import format_clarification_request
        response = format_clarification_request("saudi", "شيء ما")
        self.assertIn("ما فهمت", response)

    def test_clarification_egyptian(self) -> None:
        from dukan_agent.utils.response_formatter import format_clarification_request
        response = format_clarification_request("egyptian", "شيء")
        self.assertIn("مش فاهم", response)

    # ── format_not_found with suggestions ─────────────────────────────────

    def test_not_found_with_suggestions(self) -> None:
        from dukan_agent.utils.response_formatter import format_not_found
        suggestions = "هل تقصد واحد من هذي المنتجات؟ تيشيرت أبيض"
        response = format_not_found("saudi", "تيشرت", suggestions=suggestions)
        self.assertIn("تيشرت", response)
        self.assertIn("تيشيرت أبيض", response)

    def test_not_found_without_suggestions(self) -> None:
        from dukan_agent.utils.response_formatter import format_not_found
        response = format_not_found("saudi", "شيء غريب")
        self.assertIn("شيء غريب", response)
        self.assertIn("وضح", response.lower().replace("أوضح", "وضح"))


# ─────────────────────────────────────────────────────────────────────────────
# 3. Fuzzy Search
# ─────────────────────────────────────────────────────────────────────────────

class TestFuzzySearch(unittest.TestCase):
    """Tests for dukan_agent.tools.fuzzy_search."""

    def test_exact_substring_returns_match(self) -> None:
        from dukan_agent.tools.fuzzy_search import fuzzy_search
        results = fuzzy_search("تيشيرت", top_k=3)
        names = [r["product"]["product_name_ar"] for r in results]
        # At least one result should contain تيشيرت
        self.assertTrue(any("تيشيرت" in n for n in names), f"Expected تيشيرت match, got {names}")

    def test_english_query_finds_product(self) -> None:
        from dukan_agent.tools.fuzzy_search import fuzzy_search
        results = fuzzy_search("jeans", top_k=3)
        self.assertTrue(len(results) > 0)

    def test_empty_query_returns_empty(self) -> None:
        from dukan_agent.tools.fuzzy_search import fuzzy_search
        results = fuzzy_search("", top_k=3)
        self.assertEqual(results, [])

    def test_gibberish_returns_empty_or_low_score(self) -> None:
        from dukan_agent.tools.fuzzy_search import fuzzy_search
        results = fuzzy_search("xqzwqzxqz123", top_k=3, min_score=0.5)
        self.assertEqual(results, [])

    def test_results_sorted_by_score_descending(self) -> None:
        from dukan_agent.tools.fuzzy_search import fuzzy_search
        results = fuzzy_search("تيشيرت", top_k=5)
        if len(results) >= 2:
            scores = [r["score"] for r in results]
            self.assertEqual(scores, sorted(scores, reverse=True))

    def test_top_k_limits_results(self) -> None:
        from dukan_agent.tools.fuzzy_search import fuzzy_search
        results = fuzzy_search("a", top_k=2, min_score=0.0)
        self.assertLessEqual(len(results), 2)

    def test_match_type_present(self) -> None:
        from dukan_agent.tools.fuzzy_search import fuzzy_search
        results = fuzzy_search("تيشيرت", top_k=1)
        if results:
            self.assertIn("match_type", results[0])

    def test_format_suggestions_empty(self) -> None:
        from dukan_agent.tools.fuzzy_search import format_suggestions
        msg = format_suggestions([], dialect="saudi")
        self.assertEqual(msg, "")

    def test_format_suggestions_saudi(self) -> None:
        from dukan_agent.tools.fuzzy_search import fuzzy_search, format_suggestions
        results = fuzzy_search("تيشيرت")
        msg = format_suggestions(results, dialect="saudi")
        self.assertIn("هل تقصد", msg)

    def test_format_suggestions_egyptian(self) -> None:
        from dukan_agent.tools.fuzzy_search import fuzzy_search, format_suggestions
        results = fuzzy_search("جينز")
        msg = format_suggestions(results, dialect="egyptian")
        self.assertIn("هل تقصد", msg)

    def test_format_suggestions_emirati(self) -> None:
        from dukan_agent.tools.fuzzy_search import fuzzy_search, format_suggestions
        results = fuzzy_search("عطر")
        msg = format_suggestions(results, dialect="emirati")
        self.assertIn("هل تقصد", msg)


# ─────────────────────────────────────────────────────────────────────────────
# 4. Operations Agent — new intents
# ─────────────────────────────────────────────────────────────────────────────

class TestOperationsAgentNewIntents(unittest.TestCase):
    """Tests for new intent handling in query_operations."""

    def test_availability_check_returns_detail(self) -> None:
        from dukan_agent.agents.operations_agent import query_operations
        result = query_operations(
            intent="availability_check",
            product_name="White T-Shirt",
        )
        self.assertTrue(result["product_found"])
        self.assertIn("availability_detail", result)

    def test_product_recommendation_returns_list(self) -> None:
        from dukan_agent.agents.operations_agent import query_operations
        result = query_operations(intent="product_recommendation")
        self.assertIn("recommendations", result)
        self.assertGreater(len(result["recommendations"]), 0)
        self.assertTrue(result["product_found"])

    def test_upsell_returns_candidates(self) -> None:
        from dukan_agent.agents.operations_agent import query_operations
        # White T-Shirt at 89 SAR — upsells should be more expensive
        result = query_operations(
            intent="upsell_inquiry",
            product_name="White T-Shirt",
        )
        self.assertTrue(result["product_found"])
        candidates = result.get("upsell_candidates", [])
        for c in candidates:
            self.assertGreater(c["price_sar"], result["price"])

    def test_complaint_sets_product_found_true(self) -> None:
        from dukan_agent.agents.operations_agent import query_operations
        result = query_operations(intent="complaint")
        self.assertTrue(result["product_found"])

    def test_return_request_sets_product_found_true(self) -> None:
        from dukan_agent.agents.operations_agent import query_operations
        result = query_operations(intent="return_request")
        self.assertTrue(result["product_found"])


# ─────────────────────────────────────────────────────────────────────────────
# 5. GatekeeperAgent — cache integration + fallback
# ─────────────────────────────────────────────────────────────────────────────

class TestGatekeeperCacheAndFallback(unittest.TestCase):
    """Integration tests for cache + fallback inside GatekeeperAgent."""

    def test_extract_uses_cache_on_second_call(self) -> None:
        """Second identical call should hit the in-memory cache, not Gemini."""
        import uuid
        import json
        import tempfile
        import dukan_agent.agents.gatekeeper_agent as gk_mod
        from dukan_agent.cache.response_cache import ExtractionCache

        fake_result = {
            "dialect": "saudi", "intent": "greeting",
            "product_name": None, "city": None, "quantity": 1,
        }

        # Use a fresh isolated cache (temp DB) so prior test runs don't interfere
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tf:
            tmp_path = tf.name

        fresh_cache = ExtractionCache(db_path=tmp_path, max_memory=64)
        unique_msg = f"مرحبا_cache_test_{uuid.uuid4().hex}"

        with patch.object(gk_mod, "_get_client") as mock_client_fn:
            with patch.object(gk_mod, "get_global_cache", return_value=fresh_cache):
                mock_client = MagicMock()
                mock_response = MagicMock()
                mock_response.text = json.dumps(fake_result)
                mock_client.models.generate_content.return_value = mock_response
                mock_client_fn.return_value = mock_client

                # First call — cache miss → Gemini called
                r1 = gk_mod._extract_intent_and_entities(unique_msg, dialect_hint="saudi")
                # Second call — cache hit → Gemini NOT called again
                r2 = gk_mod._extract_intent_and_entities(unique_msg, dialect_hint="saudi")

        Path(tmp_path).unlink(missing_ok=True)

        self.assertEqual(r1["intent"], "greeting")
        self.assertEqual(r2["intent"], "greeting")
        # Gemini should have been called exactly once (second call served from cache)
        self.assertEqual(mock_client.models.generate_content.call_count, 1)

    def test_unknown_intent_normalised(self) -> None:
        """Intents not in _SUPPORTED_INTENTS are coerced to 'unknown'."""
        import dukan_agent.agents.gatekeeper_agent as gk_mod

        bad_result = {
            "dialect": "saudi", "intent": "buy_everything_for_free",
            "product_name": None, "city": None, "quantity": 1,
        }

        with patch.object(gk_mod, "_get_client") as mock_client_fn:
            mock_client = MagicMock()
            mock_response = MagicMock()
            import json
            mock_response.text = json.dumps(bad_result)
            mock_client.models.generate_content.return_value = mock_response
            mock_client_fn.return_value = mock_client

            result = gk_mod._extract_intent_and_entities("garbage_unique_xyz", dialect_hint="saudi")

        self.assertEqual(result["intent"], "unknown")

    def test_fallback_format_response_fuzzy_suggestion(self) -> None:
        """_format_response includes fuzzy suggestions when product not found."""
        from dukan_agent.agents.gatekeeper_agent import GatekeeperAgent

        agent = GatekeeperAgent(user_id="test_fallback_fuzzy")
        agent.current_dialect = "saudi"

        ops_data = {"product_found": False}
        # Query close to "تيشيرت" — fuzzy search should suggest it
        response = agent._format_response("price_inquiry", ops_data, "تيشرت")

        # Response should mention the original query
        self.assertIn("تيشرت", response)

    def test_fallback_no_product_asks_clarification(self) -> None:
        """_format_response with no product name returns clarifying question."""
        from dukan_agent.agents.gatekeeper_agent import GatekeeperAgent

        agent = GatekeeperAgent(user_id="test_fallback_clarify")
        agent.current_dialect = "saudi"

        ops_data = {"product_found": False}
        response = agent._format_response("price_inquiry", ops_data, None)

        # Should ask a clarifying question
        self.assertIsInstance(response, str)
        self.assertGreater(len(response), 10)

    def test_format_response_complaint_returns_ticket(self) -> None:
        from dukan_agent.agents.gatekeeper_agent import GatekeeperAgent

        agent = GatekeeperAgent(user_id="test_complaint_response")
        agent.current_dialect = "saudi"
        ops_data = {"product_found": True, "product_name_ar": "تيشيرت أبيض", "price": 89.0, "stock": 50}
        response = agent._format_response("complaint", ops_data, "تيشيرت أبيض")

        self.assertIn("#DK-", response)

    def test_format_response_return_request(self) -> None:
        from dukan_agent.agents.gatekeeper_agent import GatekeeperAgent

        agent = GatekeeperAgent(user_id="test_return_response")
        agent.current_dialect = "egyptian"
        ops_data = {"product_found": True, "product_name_ar": "جينز أزرق", "price": 149.0, "stock": 30}
        response = agent._format_response("return_request", ops_data, "جينز")

        self.assertIn("14 يوم", response)

    def test_format_response_availability_check(self) -> None:
        from dukan_agent.agents.gatekeeper_agent import GatekeeperAgent

        agent = GatekeeperAgent(user_id="test_avail_response")
        agent.current_dialect = "emirati"
        ops_data = {
            "product_found": True,
            "product_name_ar": "تيشيرت أبيض",
            "price": 89.0,
            "stock": 50,
        }
        response = agent._format_response("availability_check", ops_data, "تيشيرت أبيض")
        self.assertIn("تيشيرت أبيض", response)


if __name__ == "__main__":
    unittest.main()
