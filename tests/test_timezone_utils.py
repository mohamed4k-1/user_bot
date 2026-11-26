"""Tests for region/timezone resolution and detection."""

from __future__ import annotations

import unittest
from datetime import timedelta

from userbot.timezone_utils import (
    TimezoneDetector,
    parse_fixed_offset,
    resolve_timezone_name,
    suggest_timezones,
)


class TestTimezoneUtils(unittest.TestCase):
    def test_resolve_iana_and_aliases(self) -> None:
        tz_cairo = resolve_timezone_name("Africa/Cairo")
        self.assertIsNotNone(tz_cairo)
        assert tz_cairo is not None
        self.assertEqual(tz_cairo[1], "Africa/Cairo")

        tz_alias = resolve_timezone_name("london")
        self.assertIsNotNone(tz_alias)
        assert tz_alias is not None
        self.assertEqual(tz_alias[1], "Europe/London")

        tz_city = resolve_timezone_name("Berlin")
        self.assertIsNotNone(tz_city)
        assert tz_city is not None
        self.assertEqual(tz_city[1], "Europe/Berlin")

    def test_parse_fixed_offset(self) -> None:
        res = parse_fixed_offset("UTC+3")
        self.assertIsNotNone(res)
        assert res is not None
        self.assertEqual(res[0].utcoffset(None), timedelta(hours=3))
        self.assertEqual(res[1], "UTC+03:00")

        res_half = parse_fixed_offset("-05:30")
        self.assertIsNotNone(res_half)
        assert res_half is not None
        self.assertEqual(res_half[0].utcoffset(None), -timedelta(hours=5, minutes=30))

        self.assertIsNone(parse_fixed_offset("UTC+29"))

    def test_detector_auto_android_and_manual_override(self) -> None:
        calls = {"android": 0, "ip": 0}

        def fake_android() -> str:
            calls["android"] += 1
            return "Africa/Cairo"

        def fake_ip() -> str:
            calls["ip"] += 1
            return "Asia/Tokyo"

        detector = TimezoneDetector(android_reader=fake_android, ip_reader=fake_ip)
        res_auto = detector.detect(mode="auto")
        self.assertEqual(res_auto.name, "Africa/Cairo")
        self.assertEqual(res_auto.source, "android")
        self.assertEqual(res_auto.region_label, "Cairo")

        # Cached second call does not re-spawn subprocess immediately
        detector.detect(mode="auto")
        self.assertEqual(calls["android"], 1)

        res_manual = detector.detect(mode="manual", manual_tz="dubai")
        self.assertEqual(res_manual.name, "Asia/Dubai")
        self.assertEqual(res_manual.source, "manual")

        res_ip = detector.detect(mode="ip")
        self.assertEqual(res_ip.name, "Asia/Tokyo")
        self.assertEqual(res_ip.source, "ip")

    def test_suggest_timezones(self) -> None:
        matches = suggest_timezones("tokyo", limit=5)
        self.assertIn("Asia/Tokyo", matches)


if __name__ == "__main__":
    unittest.main()
