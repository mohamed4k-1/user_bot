"""Region and timezone detection, validation, and friendly name resolution."""

from __future__ import annotations

import json
import os
import re
import subprocess
import time
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone, tzinfo
from typing import Callable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

# Common city/country shortcuts so `.tz cairo` or `.tz london` works directly.
TIMEZONE_ALIASES: dict[str, str] = {
    "cairo": "Africa/Cairo",
    "egypt": "Africa/Cairo",
    "eg": "Africa/Cairo",
    "riyadh": "Asia/Riyadh",
    "ksa": "Asia/Riyadh",
    "saudi": "Asia/Riyadh",
    "mecca": "Asia/Riyadh",
    "jeddah": "Asia/Riyadh",
    "dubai": "Asia/Dubai",
    "uae": "Asia/Dubai",
    "abudhabi": "Asia/Dubai",
    "doha": "Asia/Qatar",
    "qatar": "Asia/Qatar",
    "kuwait": "Asia/Kuwait",
    "amman": "Asia/Amman",
    "jordan": "Asia/Amman",
    "beirut": "Asia/Beirut",
    "baghdad": "Asia/Baghdad",
    "iraq": "Asia/Baghdad",
    "casablanca": "Africa/Casablanca",
    "morocco": "Africa/Casablanca",
    "tunis": "Africa/Tunis",
    "algiers": "Africa/Algiers",
    "london": "Europe/London",
    "uk": "Europe/London",
    "paris": "Europe/Paris",
    "berlin": "Europe/Berlin",
    "madrid": "Europe/Madrid",
    "rome": "Europe/Rome",
    "istanbul": "Europe/Istanbul",
    "turkey": "Europe/Istanbul",
    "moscow": "Europe/Moscow",
    "ny": "America/New_York",
    "nyc": "America/New_York",
    "newyork": "America/New_York",
    "est": "America/New_York",
    "la": "America/Los_Angeles",
    "pst": "America/Los_Angeles",
    "chicago": "America/Chicago",
    "toronto": "America/Toronto",
    "tokyo": "Asia/Tokyo",
    "japan": "Asia/Tokyo",
    "seoul": "Asia/Seoul",
    "korea": "Asia/Seoul",
    "singapore": "Asia/Singapore",
    "india": "Asia/Kolkata",
    "delhi": "Asia/Kolkata",
    "mumbai": "Asia/Kolkata",
    "karachi": "Asia/Karachi",
    "pakistan": "Asia/Karachi",
    "jakarta": "Asia/Jakarta",
    "sydney": "Australia/Sydney",
    "utc": "UTC",
    "gmt": "UTC",
}

_OFFSET_RE = re.compile(r"^(?:UTC|GMT)?\s*([+-])\s*(\d{1,2})(?::?(\d{2}))?$", re.IGNORECASE)
_ANDROID_PROP_CACHE_TTL = 15.0
_IP_TZ_CACHE_TTL = 900.0  # 15 minutes


@dataclass(frozen=True)
class ResolvedTimezone:
    """Resolved timezone object along with human-readable region metadata."""

    tz: tzinfo
    name: str
    source: str  # "manual" | "android" | "env" | "system" | "ip" | "fallback"

    @property
    def region_label(self) -> str:
        """Return a short city/region label, e.g., 'Cairo' for 'Africa/Cairo'."""
        if "/" in self.name:
            return self.name.rsplit("/", 1)[-1].replace("_", " ")
        return self.name


def parse_fixed_offset(spec: str) -> tuple[tzinfo, str] | None:
    """Parse fixed UTC offset strings like '+2', 'UTC+3', or 'GMT-05:30'."""
    match = _OFFSET_RE.match(spec.strip())
    if not match:
        return None
    sign, hours_str, mins_str = match.groups()
    hours = int(hours_str)
    minutes = int(mins_str or "0")
    if hours > 23 or minutes > 59:
        return None
    delta = timedelta(hours=hours, minutes=minutes)
    if sign == "-":
        delta = -delta
    label = f"UTC{sign}{hours:02d}:{minutes:02d}"
    return timezone(delta, name=label), label


def resolve_timezone_name(query: str) -> tuple[tzinfo, str] | None:
    """Resolve an IANA name, alias, city substring, or UTC offset to (tzinfo, canonical_name)."""
    cleaned = query.strip()
    if not cleaned:
        return None

    # 1. Exact IANA zone
    try:
        return ZoneInfo(cleaned), cleaned
    except ZoneInfoNotFoundError:
        pass

    # 2. Fixed UTC offset (+2, UTC-5, GMT+03:30)
    fixed = parse_fixed_offset(cleaned)
    if fixed is not None:
        return fixed

    # 3. Friendly alias lookup
    normalized = re.sub(r"[\s_-]+", "", cleaned.lower())
    if normalized in TIMEZONE_ALIASES:
        canonical = TIMEZONE_ALIASES[normalized]
        return ZoneInfo(canonical), canonical

    # 4. Case-insensitive match across IANA zones (exact city or unique suffix)
    all_zones = sorted(available_timezones())
    lower_query = cleaned.lower().replace(" ", "_")
    exact_ci = [z for z in all_zones if z.lower() == lower_query]
    if exact_ci:
        return ZoneInfo(exact_ci[0]), exact_ci[0]

    city_matches = [
        z for z in all_zones if z.lower().rsplit("/", 1)[-1] == lower_query
    ]
    if city_matches:
        return ZoneInfo(city_matches[0]), city_matches[0]

    partial_matches = [z for z in all_zones if lower_query in z.lower()]
    if partial_matches:
        # Prefer shortest match (usually standard Continent/City over subregions)
        best = min(partial_matches, key=len)
        return ZoneInfo(best), best

    return None


def suggest_timezones(query: str, limit: int = 8) -> list[str]:
    """Return up to `limit` matching IANA timezone names for a partial query."""
    cleaned = query.strip().lower().replace(" ", "_")
    if not cleaned:
        return []
    matches = [z for z in sorted(available_timezones()) if cleaned in z.lower()]
    matches.sort(key=len)
    return matches[:limit]


def read_android_timezone() -> str | None:
    """Read Android's active timezone via `getprop persist.sys.timezone` if available."""
    try:
        proc = subprocess.run(
            ["getprop", "persist.sys.timezone"],
            capture_output=True,
            text=True,
            timeout=1.5,
            check=False,
        )
        tz_name = proc.stdout.strip()
        if tz_name:
            ZoneInfo(tz_name)
            return tz_name
    except (OSError, subprocess.SubprocessError, ZoneInfoNotFoundError):
        return None
    return None


def fetch_ip_timezone(timeout: float = 3.0) -> str | None:
    """Detect timezone via IP geolocation (used only when mode == 'ip')."""
    try:
        req = urllib.request.Request(
            "http://ip-api.com/json/?fields=status,timezone",
            headers={"User-Agent": "tg-userbot/1.0"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        if payload.get("status") == "success" and payload.get("timezone"):
            tz_name = str(payload["timezone"]).strip()
            ZoneInfo(tz_name)
            return tz_name
    except (OSError, ValueError, KeyError, ZoneInfoNotFoundError):
        return None
    return None


class TimezoneDetector:
    """Detects the active timezone with caching and clean fallbacks."""

    def __init__(
        self,
        android_reader: Callable[[], str | None] = read_android_timezone,
        ip_reader: Callable[[], str | None] = fetch_ip_timezone,
    ) -> None:
        self._android_reader = android_reader
        self._ip_reader = ip_reader
        self._cached_android_tz: str | None = None
        self._cached_android_ts: float = 0.0
        self._cached_ip_tz: str | None = None
        self._cached_ip_ts: float = 0.0

    def invalidate_cache(self) -> None:
        """Clear cached region detections so the next lookup refreshes immediately."""
        self._cached_android_ts = 0.0
        self._cached_ip_ts = 0.0

    def _get_android_tz(self) -> str | None:
        now = time.monotonic()
        if (now - self._cached_android_ts) >= _ANDROID_PROP_CACHE_TTL:
            self._cached_android_tz = self._android_reader()
            self._cached_android_ts = now
        return self._cached_android_tz

    def _get_ip_tz(self) -> str | None:
        now = time.monotonic()
        if (now - self._cached_ip_ts) >= _IP_TZ_CACHE_TTL:
            detected = self._ip_reader()
            if detected:
                self._cached_ip_tz = detected
            self._cached_ip_ts = now
        return self._cached_ip_tz

    def detect(
        self,
        mode: str = "auto",
        manual_tz: str = "",
        fallback_tz: str = "UTC",
    ) -> ResolvedTimezone:
        """Resolve the current timezone according to configured mode."""
        if mode == "manual" and manual_tz:
            resolved = resolve_timezone_name(manual_tz)
            if resolved is not None:
                return ResolvedTimezone(tz=resolved[0], name=resolved[1], source="manual")

        if mode == "ip":
            ip_tz = self._get_ip_tz()
            if ip_tz:
                return ResolvedTimezone(tz=ZoneInfo(ip_tz), name=ip_tz, source="ip")

        if mode == "auto":
            android_tz = self._get_android_tz()
            if android_tz:
                return ResolvedTimezone(
                    tz=ZoneInfo(android_tz), name=android_tz, source="android"
                )
            env_tz = os.getenv("TZ", "").strip()
            if env_tz:
                resolved = resolve_timezone_name(env_tz)
                if resolved is not None:
                    return ResolvedTimezone(
                        tz=resolved[0], name=resolved[1], source="env"
                    )
            local_dt = datetime.now().astimezone()
            if local_dt.tzinfo is not None:
                tz_name = local_dt.tzname() or "Local"
                return ResolvedTimezone(
                    tz=local_dt.tzinfo, name=tz_name, source="system"
                )

        # Fallback path if requested mode couldn't resolve
        if manual_tz:
            resolved = resolve_timezone_name(manual_tz)
            if resolved is not None:
                return ResolvedTimezone(tz=resolved[0], name=resolved[1], source="manual")

        fb = resolve_timezone_name(fallback_tz)
        if fb is not None:
            return ResolvedTimezone(tz=fb[0], name=fb[1], source="fallback")
        return ResolvedTimezone(tz=timezone.utc, name="UTC", source="fallback")

    def current_time(
        self,
        mode: str = "auto",
        manual_tz: str = "",
        fallback_tz: str = "UTC",
    ) -> tuple[datetime, ResolvedTimezone]:
        """Return (timezone-aware current datetime, ResolvedTimezone)."""
        resolved = self.detect(mode=mode, manual_tz=manual_tz, fallback_tz=fallback_tz)
        return datetime.now(resolved.tz), resolved
