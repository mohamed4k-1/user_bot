"""Async unit tests for ProfileManager using a mocked Telethon client."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from telethon.errors import FloodWaitError
from telethon.tl.functions.account import UpdateProfileRequest
from telethon.tl.functions.users import GetFullUserRequest

from userbot.config import SettingsStore
from userbot.profile_manager import ProfileManager
from userbot.timezone_utils import TimezoneDetector


class _FakeClient:
    def __init__(self, first_name: str = "Alex", last_name: str = "Real", bio: str = "Hello") -> None:
        self.me = SimpleNamespace(id=42, first_name=first_name, last_name=last_name, username="alex")
        self.bio = bio
        self.profile_updates: list[dict[str, str | None]] = []
        self.raise_flood_wait = False

    async def get_me(self):
        return self.me

    async def __call__(self, request):
        if isinstance(request, GetFullUserRequest):
            return SimpleNamespace(full_user=SimpleNamespace(about=self.bio))
        if isinstance(request, UpdateProfileRequest):
            if self.raise_flood_wait:
                raise FloodWaitError(request=request, capture=12)
            self.profile_updates.append(
                {
                    "first_name": request.first_name,
                    "last_name": request.last_name,
                    "about": request.about,
                }
            )
            if request.first_name is not None:
                self.me.first_name = request.first_name
            if request.last_name is not None:
                self.me.last_name = request.last_name
            if request.about is not None:
                self.bio = request.about
            return True
        raise AssertionError(f"Unexpected request: {type(request)}")


class TestProfileManager(unittest.IsolatedAsyncioTestCase):
    async def test_capture_sync_dedup_and_restore(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = SettingsStore(path=Path(tmp) / "config.json")
            store.update("timezone", mode="manual", manual_tz="Africa/Cairo")
            store.update("clock", enabled=True, place="last_name", style="plain")
            client = _FakeClient(first_name="Alex", last_name="Real", bio="Orig bio")
            detector = TimezoneDetector(android_reader=lambda: "Africa/Cairo")
            manager = ProfileManager(client=client, store=store, tz_detector=detector)

            # First sync captures backup and pushes initial profile update
            await manager.sync_once()
            self.assertEqual(len(client.profile_updates), 1)
            backup = store.get("profile_backup")
            self.assertEqual(backup["first_name"], "Alex")
            self.assertEqual(backup["last_name"], "Real")
            self.assertEqual(backup["bio"], "Orig bio")

            # Immediate second sync within same minute must NOT issue another RPC
            await manager.sync_once()
            self.assertEqual(len(client.profile_updates), 1)

            # Changing style forces an update
            store.update("clock", style="bold")
            await manager.sync_once()
            self.assertEqual(len(client.profile_updates), 2)

            # Restore restores original name
            await manager.restore_name()
            self.assertEqual(client.me.first_name, "Alex")
            self.assertEqual(client.me.last_name, "Real")

    async def test_flood_wait_propagates_from_sync_once(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = SettingsStore(path=Path(tmp) / "config.json")
            store.update("timezone", mode="manual", manual_tz="UTC")
            client = _FakeClient()
            client.raise_flood_wait = True
            detector = TimezoneDetector(android_reader=lambda: "UTC")
            manager = ProfileManager(client=client, store=store, tz_detector=detector)
            with self.assertRaises(FloodWaitError):
                await manager.sync_once()


if __name__ == "__main__":
    unittest.main()
