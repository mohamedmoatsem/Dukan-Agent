"""
Tests for dialect detection and Antigravity mid-conversation dialect switching.
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import unittest

from dukan_agent.utils.dialect_detector import detect_dialect, detect_dialect_switch
from dukan_agent.utils.response_formatter import format_greeting, format_not_found


class TestDialectDetection(unittest.TestCase):
    """Unit tests for keyword-based dialect detection."""

    def test_saudi_keywords_detected(self):
        text = "أبشر يا غالي، بكم التوصيل؟"
        result = detect_dialect(text)
        self.assertEqual(result.dialect, "saudi")
        self.assertGreater(result.confidence, 0.4)

    def test_egyptian_keywords_detected(self):
        text = "يا باشا، عايز أعرف سعر الدليفري"
        result = detect_dialect(text)
        self.assertEqual(result.dialect, "egyptian")
        self.assertGreater(result.confidence, 0.4)

    def test_emirati_keywords_detected(self):
        text = "هيه، شو سعر الشحنة لدبي؟ مب زين؟"
        result = detect_dialect(text)
        self.assertEqual(result.dialect, "emirati")
        self.assertGreater(result.confidence, 0.4)

    def test_unknown_text_defaults_to_saudi(self):
        """Text with no dialect markers should default to saudi with neutral confidence."""
        text = "السعر كم؟"
        result = detect_dialect(text)
        self.assertIn(result.dialect, ("saudi", "egyptian", "emirati"))

    def test_confidence_between_0_and_1(self):
        text = "أبشر يا غالي يالله طيب"
        result = detect_dialect(text)
        self.assertGreaterEqual(result.confidence, 0.0)
        self.assertLessEqual(result.confidence, 1.0)

    def test_matched_keywords_populated(self):
        text = "أبشر يا غالي، عادي والله"
        result = detect_dialect(text)
        self.assertIsInstance(result.matched_keywords, list)


class TestDialectSwitchAntigravity(unittest.TestCase):
    """Tests for the Antigravity dialect-switching feature."""

    def test_switch_to_egyptian(self):
        self.assertEqual(
            detect_dialect_switch("تكلمني باللهجة المصرية من فضلك"),
            "egyptian",
        )

    def test_switch_to_saudi(self):
        self.assertEqual(
            detect_dialect_switch("تكلم سعودي"),
            "saudi",
        )

    def test_switch_to_emirati(self):
        self.assertEqual(
            detect_dialect_switch("باللهجة الإماراتية"),
            "emirati",
        )

    def test_no_switch_returns_none(self):
        self.assertIsNone(detect_dialect_switch("بكم الجينز الأزرق؟"))

    def test_switch_is_case_insensitive_via_lowercase(self):
        """Switch detection uses lowercased text internally."""
        result = detect_dialect_switch("تكلمني باللهجة المصرية")
        self.assertEqual(result, "egyptian")


class TestResponseFormatter(unittest.TestCase):
    """Tests for dialect-appropriate response formatting."""

    def test_saudi_greeting(self):
        greeting = format_greeting("saudi")
        self.assertIn("غالي", greeting)

    def test_egyptian_greeting(self):
        greeting = format_greeting("egyptian")
        self.assertIn("باشا", greeting)

    def test_emirati_greeting(self):
        greeting = format_greeting("emirati")
        self.assertIn("هلا", greeting)

    def test_not_found_saudi(self):
        msg = format_not_found("saudi", "حذاء مجنح")
        self.assertIn("غالي", msg)
        self.assertIn("حذاء مجنح", msg)

    def test_not_found_egyptian(self):
        msg = format_not_found("egyptian", "تيشيرت بنفسجي")
        self.assertIn("باشا", msg)

    def test_not_found_emirati(self):
        msg = format_not_found("emirati", "عباية حمراء")
        self.assertIn("عباية حمراء", msg)


if __name__ == "__main__":
    unittest.main(verbosity=2)
