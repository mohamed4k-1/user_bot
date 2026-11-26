"""Plugin registry and shared context for Telegram userbot commands."""

from __future__ import annotations

import re
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Pattern

from telethon import TelegramClient

from ..config import SettingsStore
from ..profile_manager import ProfileManager
from ..timezone_utils import TimezoneDetector


@dataclass
class AppContext:
    """Runtime dependencies shared across all userbot plugins."""

    client: TelegramClient
    store: SettingsStore
    tz_detector: TimezoneDetector
    profile_manager: ProfileManager
    cmd_prefix: str = "."
    started_at: float = field(default_factory=time.monotonic)
    bot_sent_ids: deque[int] = field(default_factory=lambda: deque(maxlen=200))

    def cmd_pattern(self, name: str, has_args: bool = True) -> Pattern[str]:
        """Compile a case-insensitive outgoing command regex for `name`."""
        prefix = re.escape(self.cmd_prefix)
        cmd = re.escape(name)
        if has_args:
            return re.compile(rf"^{prefix}{cmd}(?:\s+(.*))?$", re.IGNORECASE | re.DOTALL)
        return re.compile(rf"^{prefix}{cmd}\s*$", re.IGNORECASE)


def register_all_plugins(ctx: AppContext) -> None:
    """Attach all built-in customization handlers to the Telethon client."""
    from . import afk, clock_bio, utils

    clock_bio.register(ctx)
    afk.register(ctx)
    utils.register(ctx)
