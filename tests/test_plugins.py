"""Tests for plugin registration, command regex matching, and helper formatting."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from userbot.config import SettingsStore
from userbot.plugins import AppContext, register_all_plugins
from userbot.plugins.afk import format_elapsed
from userbot.profile_manager import ProfileManager
from userbot.timezone_utils import TimezoneDetector


class _HandlerFakeClient:
    def __init__(self) -> None:
        self.handlers: list[tuple] = []

    def on(self, event_builder):
        def decorator(func):
            self.handlers.append((event_builder, func))
            return func

        return decorator


class TestPlugins(unittest.TestCase):
    def test_register_all_plugins_and_cmd_regex(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client = _HandlerFakeClient()
            store = SettingsStore(path=Path(tmp) / "config.json")
            detector = TimezoneDetector(android_reader=lambda: "Africa/Cairo")
            manager = ProfileManager(client=client, store=store, tz_detector=detector)
            ctx = AppContext(
                client=client,
                store=store,
                tz_detector=detector,
                profile_manager=manager,
                cmd_prefix=".",
            )
            register_all_plugins(ctx)
            # Expect 3 clock_bio + 3 afk + 10 utils = 16 handlers
            self.assertEqual(len(client.handlers), 16)

            pat_clock = ctx.cmd_pattern("clock")
            self.assertIsNotNone(pat_clock.match(".clock"))
            self.assertEqual(pat_clock.match(".clock style bold").group(1), "style bold")
            self.assertIsNone(pat_clock.match("...clock"))

            pat_ping = ctx.cmd_pattern("ping", has_args=False)
            self.assertIsNotNone(pat_ping.match(".ping"))
            self.assertIsNone(pat_ping.match(".ping extra"))

    def test_format_elapsed(self) -> None:
        self.assertEqual(format_elapsed(0), "0s")
        self.assertEqual(format_elapsed(75), "1m 15s")
        self.assertEqual(format_elapsed(3665), "1h 1m 5s")
        self.assertEqual(format_elapsed(90061), "1d 1h 1m 1s")


if __name__ == "__main__":
    unittest.main()
