"""Configuration and persistent JSON state management for the Telegram userbot."""

from __future__ import annotations

import copy
import json
import os
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_ENV_PATH = BASE_DIR / ".env"
DEFAULT_CONFIG_PATH = BASE_DIR / "config.json"

DEFAULT_SETTINGS: dict[str, Any] = {
    "clock": {
        "enabled": True,
        "place": "last_name",  # "last_name" | "first_name"
        "style": "bold",  # see clock_formatter.DIGIT_STYLES
        "format_24h": True,
        "show_ampm": True,
        "emoji_mode": "auto",  # "auto" | "static" | "none" | custom emoji string
        "static_emoji": "⏰",
        "prefix": "",  # Optional text before clock (e.g. "|" or "『")
        "suffix": "",  # Optional text after clock (e.g. "』")
        "base_first_name": "",  # Used when place == "first_name" (empty = original)
        "show_tz_abbr": False,
    },
    "timezone": {
        "mode": "auto",  # "auto" (Android/system) | "ip" | "manual"
        "manual_tz": "",  # e.g. "Africa/Cairo", "Europe/London", "UTC+2"
        "fallback_tz": "UTC",
    },
    "bio": {
        "enabled": False,
        "template": "{emoji} {time} ({region}) • Available",
        "quotes": [
            "Building something cool.",
            "Stay curious.",
            "Focus mode.",
        ],
        "quote_rotate_minutes": 10,
        "max_length": 70,
    },
    "afk": {
        "enabled": False,
        "reason": "",
        "since": None,  # ISO timestamp
        "auto_off_on_message": True,
        "cooldown_seconds": 300,
    },
    "antidelete": {
        "enabled": False,
        "log_edits": True,
        "max_cache": 500,
    },
    "profile_backup": {
        "captured": False,
        "first_name": "",
        "last_name": "",
        "bio": "",
    },
}


@dataclass(frozen=True)
class Credentials:
    """Telegram MTProto API credentials and launch settings."""

    api_id: int
    api_hash: str
    session_name: str
    session_string: str
    cmd_prefix: str
    default_timezone: str

    @property
    def session_path(self) -> Path:
        """Return the absolute path prefix for the Telethon session file."""
        candidate = Path(self.session_name)
        if candidate.is_absolute():
            return candidate
        return BASE_DIR / self.session_name


def load_credentials(env_path: Path | None = None) -> Credentials:
    """Load API credentials from environment variables or a `.env` file."""
    target_env = env_path or DEFAULT_ENV_PATH
    if target_env.exists():
        load_dotenv(dotenv_path=target_env, override=False)

    raw_api_id = os.getenv("API_ID", "").strip()
    api_hash = os.getenv("API_HASH", "").strip()
    if not raw_api_id or not api_hash:
        raise ValueError(
            "API_ID and API_HASH must be set in .env or environment variables. "
            "Run setup_wizard.py or create .env from .env.example."
        )

    try:
        api_id = int(raw_api_id)
    except ValueError as exc:
        raise ValueError(f"API_ID must be an integer, got: {raw_api_id!r}") from exc

    session_name = os.getenv("SESSION_NAME", "my_account").strip() or "my_account"
    session_string = os.getenv("SESSION_STRING", "").strip()
    cmd_prefix = os.getenv("CMD_PREFIX", ".").strip() or "."
    default_timezone = os.getenv("DEFAULT_TIMEZONE", "").strip()
    return Credentials(
        api_id=api_id,
        api_hash=api_hash,
        session_name=session_name,
        session_string=session_string,
        cmd_prefix=cmd_prefix,
        default_timezone=default_timezone,
    )


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Merge override dict recursively into a copy of base dict."""
    merged = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = copy.deepcopy(value)
    return merged


class SettingsStore:
    """Thread-safe JSON persistence for bot customization settings."""

    def __init__(self, path: Path | None = None, default_tz: str = "") -> None:
        self.path = path or DEFAULT_CONFIG_PATH
        self._lock = threading.RLock()
        self.data: dict[str, Any] = copy.deepcopy(DEFAULT_SETTINGS)
        self._default_tz = default_tz.strip()
        self.load()

    def load(self) -> dict[str, Any]:
        """Load settings from disk or CONFIG_JSON env var, creating defaults if absent."""
        with self._lock:
            if self.path.exists():
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    self.data = _deep_merge(DEFAULT_SETTINGS, raw)
            else:
                env_json = os.getenv("CONFIG_JSON", "").strip()
                if env_json:
                    try:
                        parsed = json.loads(env_json)
                        if isinstance(parsed, dict):
                            self.data = _deep_merge(DEFAULT_SETTINGS, parsed)
                    except json.JSONDecodeError as exc:
                        raise ValueError("CONFIG_JSON environment variable is not valid JSON.") from exc
                if self._default_tz:
                    self.data["timezone"]["mode"] = "manual"
                    self.data["timezone"]["manual_tz"] = self._default_tz
                self.save()
            return copy.deepcopy(self.data)

    def save(self) -> None:
        """Atomically write current settings to disk."""
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            payload = json.dumps(self.data, indent=2, ensure_ascii=False) + "\n"
            fd, tmp_name = tempfile.mkstemp(
                prefix=".config.", suffix=".tmp", dir=str(self.path.parent)
            )
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    handle.write(payload)
                os.replace(tmp_name, self.path)
            except Exception:
                if os.path.exists(tmp_name):
                    os.unlink(tmp_name)
                raise

    def get(self, section: str, key: str | None = None, default: Any = None) -> Any:
        """Read a section dict or specific setting key safely."""
        with self._lock:
            sec = self.data.get(section, {})
            if key is None:
                return copy.deepcopy(sec)
            return copy.deepcopy(sec.get(key, default))

    def update(self, section: str, **updates: Any) -> dict[str, Any]:
        """Update keys within a settings section and persist to disk."""
        with self._lock:
            sec = self.data.setdefault(section, {})
            sec.update(updates)
            self.save()
            return copy.deepcopy(sec)
