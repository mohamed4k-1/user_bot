"""Tests for clock formatting, Unicode styles, length guards, and dynamic bio."""

from __future__ import annotations

import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from userbot.clock_formatter import (
    MAX_FIRST_NAME_LEN,
    MAX_LAST_NAME_LEN,
    build_bio_text,
    build_profile_names,
    dynamic_clock_emoji,
    format_clock_badge,
    stylize_digits,
)
from userbot.timezone_utils import ResolvedTimezone


class TestClockFormatter(unittest.TestCase):
    def setUp(self) -> None:
        self.tz = ResolvedTimezone(
            tz=ZoneInfo("Africa/Cairo"),
            name="Africa/Cairo",
            source="android",
        )
        self.dt = datetime(2026, 11, 26, 18, 45, tzinfo=self.tz.tz)

    def test_digit_styles(self) -> None:
        self.assertEqual(stylize_digits("10:01", "bold"), "𝟏𝟎:𝟎𝟏")
        self.assertEqual(stylize_digits("10:01", "plain"), "10:01")
        self.assertEqual(stylize_digits("10:01", "double"), "𝟙𝟘:𝟘𝟙")
        self.assertEqual(stylize_digits("7:45", "circled"), "⑦:④⑤")
        self.assertEqual(stylize_digits("7:45", "filled"), "❼:❹❺")
        self.assertEqual(stylize_digits("7:45", "fullwidth"), "７:４５")
        self.assertEqual(stylize_digits("7:45", "sub"), "₇:₄₅")

    def test_dynamic_clock_emoji(self) -> None:
        self.assertEqual(dynamic_clock_emoji(datetime(2026, 1, 1, 12, 0)), "🕛")
        self.assertEqual(dynamic_clock_emoji(datetime(2026, 1, 1, 15, 30)), "🕞")
        self.assertEqual(dynamic_clock_emoji(datetime(2026, 1, 1, 18, 45)), "🕖")

    def test_last_name_and_first_name_placement(self) -> None:
        clock_cfg = {
            "place": "last_name",
            "style": "bold",
            "format_24h": True,
            "emoji_mode": "auto",
            "prefix": "",
            "base_first_name": "",
            "show_tz_abbr": False,
        }
        first, last = build_profile_names(
            self.dt, self.tz, clock_cfg, orig_first_name="Alex", orig_last_name="Smith"
        )
        self.assertEqual(first, "Alex")
        self.assertEqual(last, "🕖 𝟏𝟖:𝟒𝟓")

        clock_cfg["place"] = "first_name"
        first2, last2 = build_profile_names(
            self.dt, self.tz, clock_cfg, orig_first_name="Alex", orig_last_name="Smith"
        )
        self.assertEqual(first2, "Alex | 🕖 𝟏𝟖:𝟒𝟓")
        self.assertEqual(last2, "Smith")

    def test_long_name_truncation_within_telegram_limits(self) -> None:
        clock_cfg = {
            "place": "first_name",
            "style": "bold",
            "format_24h": True,
            "emoji_mode": "static",
            "static_emoji": "⏰",
            "prefix": "",
            "base_first_name": "A" * 80,
            "show_tz_abbr": True,
        }
        first, last = build_profile_names(
            self.dt, self.tz, clock_cfg, orig_first_name="Alex", orig_last_name="B" * 80
        )
        self.assertLessEqual(len(first), MAX_FIRST_NAME_LEN)
        self.assertLessEqual(len(last), MAX_LAST_NAME_LEN)
        self.assertIn("⏰", first)

    def test_12h_format_and_badge(self) -> None:
        clock_cfg = {
            "style": "plain",
            "format_24h": False,
            "emoji_mode": "none",
            "prefix": "|",
            "show_tz_abbr": True,
        }
        badge = format_clock_badge(self.dt, self.tz, clock_cfg)
        self.assertEqual(badge, "| 6:45 PM (EET)")

    def test_12h_without_ampm_and_framed_unique_style(self) -> None:
        clock_cfg = {
            "style": "filled",
            "format_24h": False,
            "show_ampm": False,
            "emoji_mode": "none",
            "prefix": "『",
            "suffix": "』",
            "show_tz_abbr": False,
        }
        badge = format_clock_badge(self.dt, self.tz, clock_cfg)
        self.assertEqual(badge, "『 ❻:❹❺ 』")

    def test_bio_template_and_truncation(self) -> None:
        clock_cfg = {"style": "bold", "format_24h": True}
        bio_cfg = {
            "template": "{emoji} {time} ({region}) • {quote}",
            "quotes": ["First quote", "Second quote"],
            "quote_rotate_minutes": 10,
            "max_length": 70,
        }
        bio = build_bio_text(self.dt, self.tz, clock_cfg, bio_cfg)
        self.assertIn("𝟏𝟖:𝟒𝟓", bio)
        self.assertIn("Cairo", bio)
        self.assertLessEqual(len(bio), 70)


if __name__ == "__main__":
    unittest.main()
