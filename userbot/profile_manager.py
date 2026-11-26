"""Safe Telegram profile updater loop with backup/restore and FloodWait handling."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Any

from telethon import TelegramClient
from telethon.errors import FloodWaitError
from telethon.tl.functions.account import UpdateProfileRequest
from telethon.tl.functions.users import GetFullUserRequest

from .clock_formatter import build_bio_text, build_profile_names
from .config import SettingsStore
from .timezone_utils import TimezoneDetector

logger = logging.getLogger("userbot.profile")


class ProfileManager:
    """Coordinates live clock and dynamic bio profile updates safely."""

    def __init__(
        self,
        client: TelegramClient,
        store: SettingsStore,
        tz_detector: TimezoneDetector,
    ) -> None:
        self.client = client
        self.store = store
        self.tz_detector = tz_detector
        self._last_first: str | None = None
        self._last_last: str | None = None
        self._last_bio: str | None = None
        self._wakeup = asyncio.Event()
        self._task: asyncio.Task[None] | None = None

    async def capture_original_profile(
        self,
        force_name: bool = False,
        force_bio: bool = False,
    ) -> dict[str, Any]:
        """Save the user's real name and bio before bot edits overwrite them."""
        backup = self.store.get("profile_backup")
        need_initial = not backup.get("captured")
        if not (need_initial or force_name or force_bio):
            return backup

        me = await self.client.get_me()
        updates: dict[str, Any] = {"captured": True}
        if need_initial or force_name:
            updates["first_name"] = me.first_name or ""
            updates["last_name"] = me.last_name or ""

        if need_initial or force_bio:
            about = ""
            try:
                full = await self.client(GetFullUserRequest(me.id))
                about = (full.full_user.about or "").strip()
            except Exception as exc:  # pragma: no cover - defensive against RPC quirks
                logger.warning("Could not fetch current bio for backup: %s", exc)
            updates["bio"] = about

        saved = self.store.update("profile_backup", **updates)
        logger.info(
            "Captured profile backup: %r %r",
            saved["first_name"],
            saved["last_name"],
        )
        return saved

    def trigger_refresh(self) -> None:
        """Wake up the background loop immediately after settings change."""
        self._wakeup.set()

    async def sync_once(self) -> tuple[datetime, str]:
        """Compute desired profile fields and push only changed values to Telegram."""
        backup = await self.capture_original_profile()
        clock_cfg = self.store.get("clock")
        bio_cfg = self.store.get("bio")
        tz_cfg = self.store.get("timezone")

        now_dt, resolved_tz = self.tz_detector.current_time(
            mode=tz_cfg.get("mode", "auto"),
            manual_tz=tz_cfg.get("manual_tz", ""),
            fallback_tz=tz_cfg.get("fallback_tz", "UTC"),
        )

        kwargs: dict[str, str] = {}

        if clock_cfg.get("enabled"):
            target_first, target_last = build_profile_names(
                now_dt,
                resolved_tz,
                clock_cfg,
                orig_first_name=backup.get("first_name", ""),
                orig_last_name=backup.get("last_name", ""),
            )
            if target_first != self._last_first:
                kwargs["first_name"] = target_first
            if target_last != self._last_last:
                kwargs["last_name"] = target_last

        if bio_cfg.get("enabled"):
            target_bio = build_bio_text(now_dt, resolved_tz, clock_cfg, bio_cfg)
            if target_bio != self._last_bio:
                kwargs["about"] = target_bio

        if kwargs:
            await self.client(UpdateProfileRequest(**kwargs))
            if "first_name" in kwargs:
                self._last_first = kwargs["first_name"]
            if "last_name" in kwargs:
                self._last_last = kwargs["last_name"]
            if "about" in kwargs:
                self._last_bio = kwargs["about"]
            logger.info("Updated profile: %s [%s]", kwargs, resolved_tz.name)

        return now_dt, resolved_tz.name

    async def restore_name(self) -> None:
        """Restore the original first_name and last_name from backup."""
        backup = self.store.get("profile_backup")
        if not backup.get("captured"):
            return
        first_name = backup.get("first_name") or "User"
        last_name = backup.get("last_name") or ""
        await self.client(
            UpdateProfileRequest(first_name=first_name, last_name=last_name)
        )
        self._last_first = first_name
        self._last_last = last_name
        logger.info("Restored original profile name: %r %r", first_name, last_name)

    async def restore_bio(self) -> None:
        """Restore the original bio from backup."""
        backup = self.store.get("profile_backup")
        if not backup.get("captured"):
            return
        bio = backup.get("bio") or ""
        await self.client(UpdateProfileRequest(about=bio))
        self._last_bio = bio
        logger.info("Restored original profile bio.")

    async def run_loop(self) -> None:
        """Continuously align updates to the top of each minute."""
        logger.info("Profile updater loop started.")
        while True:
            sleep_seconds = 60.0
            try:
                now_dt, _ = await self.sync_once()
                # Aim slightly past :00 so the minute always advances cleanly
                sleep_seconds = max(1.0, 60.2 - now_dt.second - (now_dt.microsecond / 1_000_000))
            except FloodWaitError as exc:
                wait_for = int(getattr(exc, "seconds", 30)) + 2
                logger.warning("Telegram FloodWait hit; sleeping %ds", wait_for)
                sleep_seconds = float(wait_for)
            except asyncio.CancelledError:
                logger.info("Profile updater loop cancelled.")
                raise
            except Exception as exc:
                logger.exception("Profile update error (retrying in 15s): %s", exc)
                sleep_seconds = 15.0

            self._wakeup.clear()
            try:
                await asyncio.wait_for(self._wakeup.wait(), timeout=sleep_seconds)
            except asyncio.TimeoutError:
                pass

    def start(self) -> asyncio.Task[None]:
        """Start the background updater task if not already running."""
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self.run_loop(), name="profile-clock-loop")
        return self._task

    async def stop(self) -> None:
        """Cancel the background updater task cleanly."""
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
