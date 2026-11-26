"""Clock, Unicode digit styles, emoji helpers, and profile text formatting."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .timezone_utils import ResolvedTimezone

# Telegram API profile field length limits (non-Premium safe defaults)
MAX_FIRST_NAME_LEN = 64
MAX_LAST_NAME_LEN = 64
DEFAULT_MAX_BIO_LEN = 70

DIGIT_STYLES: dict[str, str] = {
    "bold": "𝟎𝟏𝟐𝟑𝟒𝟓𝟔𝟕𝟖𝟗",
    "mono": "𝟶𝟷𝟸𝟹𝟺𝟻𝟼𝟽𝟾𝟿",
    "double": "𝟘𝟙𝟚𝟛𝟜𝟝𝟞𝟟𝟠𝟡",
    "sans": "𝟬𝟭𝟮𝟯𝟰𝟱𝟲𝟳𝟴𝟵",
    "plain": "0123456789",
    "super": "⁰¹²³⁴⁵⁶⁷⁸⁹",
    "sub": "₀₁₂₃₄₅₆₇₈₉",
    "circled": "⓪①②③④⑤⑥⑦⑧⑨",
    "filled": "⓿❶❷❸❹❺❻❼❽❾",
    "fullwidth": "０１２３４５６７８９",
}

CLOCK_FRAMES: dict[str, tuple[str, str]] = {
    "none": ("", ""),
    "corner": ("「", "」"),
    "double": ("『", "』"),
    "box": ("【", "】"),
    "dots": ("•", "•"),
    "spark": ("✦", "✦"),
    "minimal": ("|", ""),
}

_CLOCK_EMOJIS_HOUR = [
    "🕛", "🕐", "🕑", "🕒", "🕓", "🕔",
    "🕕", "🕖", "🕗", "🕘", "🕙", "🕚",
]
_CLOCK_EMOJIS_HALF = [
    "🕧", "🕜", "🕝", "🕞", "🕟", "🕠",
    "🕡", "🕢", "🕣", "🕤", "🕥", "🕦",
]


def stylize_digits(text: str, style: str = "bold") -> str:
    """Convert ASCII digits 0-9 into the chosen Unicode font style."""
    table_chars = DIGIT_STYLES.get(style, DIGIT_STYLES["plain"])
    if table_chars == DIGIT_STYLES["plain"]:
        return text
    trans = str.maketrans("0123456789", table_chars)
    return text.translate(trans)


def dynamic_clock_emoji(dt: datetime) -> str:
    """Return the nearest 12-hour analog clock emoji for `dt`."""
    # Snap to nearest 30 minutes
    total_minutes = (dt.hour % 12) * 60 + dt.minute
    rounded_half_hours = round(total_minutes / 30) % 24
    hour_index = (rounded_half_hours // 2) % 12
    is_half = (rounded_half_hours % 2) == 1
    return _CLOCK_EMOJIS_HALF[hour_index] if is_half else _CLOCK_EMOJIS_HOUR[hour_index]


def pick_clock_emoji(dt: datetime, clock_cfg: dict[str, Any]) -> str:
    """Select the clock emoji according to `emoji_mode` configuration."""
    mode = str(clock_cfg.get("emoji_mode", "auto")).strip()
    if mode == "none":
        return ""
    if mode == "auto":
        return dynamic_clock_emoji(dt)
    if mode == "static":
        return str(clock_cfg.get("static_emoji", "⏰")).strip()
    return mode


def format_time_text(dt: datetime, clock_cfg: dict[str, Any]) -> str:
    """Format the stylized clock string (without prefix/emoji), e.g. '𝟏𝟖:𝟒𝟓'."""
    use_24h = bool(clock_cfg.get("format_24h", True))
    show_ampm = bool(clock_cfg.get("show_ampm", True))
    style = str(clock_cfg.get("style", "bold"))
    if use_24h:
        raw = dt.strftime("%H:%M")
    elif show_ampm:
        raw = dt.strftime("%I:%M %p").lstrip("0")
    else:
        raw = dt.strftime("%I:%M").lstrip("0")
    return stylize_digits(raw, style=style)


def format_clock_badge(
    dt: datetime,
    tz_info: ResolvedTimezone,
    clock_cfg: dict[str, Any],
) -> str:
    """Build the full clock badge string, e.g. '🕒 𝟏𝟖:𝟒𝟓'."""
    parts: list[str] = []
    prefix = str(clock_cfg.get("prefix", "")).strip()
    if prefix:
        parts.append(prefix)

    emoji = pick_clock_emoji(dt, clock_cfg)
    time_str = format_time_text(dt, clock_cfg)
    if emoji:
        parts.append(f"{emoji} {time_str}")
    else:
        parts.append(time_str)

    if clock_cfg.get("show_tz_abbr"):
        abbr = dt.tzname() or tz_info.region_label
        parts.append(f"({abbr})")

    suffix = str(clock_cfg.get("suffix", "")).strip()
    if suffix:
        parts.append(suffix)

    return " ".join(parts)


def truncate_text(text: str, max_len: int) -> str:
    """Safely truncate text to `max_len` characters without exceeding Telegram limits."""
    if max_len <= 0:
        return ""
    if len(text) <= max_len:
        return text
    if max_len == 1:
        return text[:1]
    return text[: max_len - 1].rstrip() + "…"


def build_profile_names(
    dt: datetime,
    tz_info: ResolvedTimezone,
    clock_cfg: dict[str, Any],
    orig_first_name: str,
    orig_last_name: str,
) -> tuple[str, str]:
    """Compute target (first_name, last_name) for the live clock."""
    badge = format_clock_badge(dt, tz_info, clock_cfg)
    place = clock_cfg.get("place", "last_name")
    base_first = str(clock_cfg.get("base_first_name", "")).strip() or orig_first_name or "User"

    if place == "first_name":
        separator = "" if str(clock_cfg.get("prefix", "")).strip() else "| "
        suffix = f" {separator}{badge}".rstrip()
        max_base = max(1, MAX_FIRST_NAME_LEN - len(suffix))
        trimmed_base = base_first[:max_base].rstrip()
        if not trimmed_base:
            trimmed_base = base_first[:1]
        first_name = f"{trimmed_base}{suffix}"[:MAX_FIRST_NAME_LEN]
        last_name = truncate_text(orig_last_name, MAX_LAST_NAME_LEN)
        return first_name, last_name

    # Default: place == "last_name"
    first_name = truncate_text(base_first, MAX_FIRST_NAME_LEN) or "User"
    last_name = truncate_text(badge, MAX_LAST_NAME_LEN)
    return first_name, last_name


def build_bio_text(
    dt: datetime,
    tz_info: ResolvedTimezone,
    clock_cfg: dict[str, Any],
    bio_cfg: dict[str, Any],
) -> str:
    """Render dynamic bio template with current time, region, and rotating quote."""
    template = str(bio_cfg.get("template", "{emoji} {time} ({region})"))
    quotes = bio_cfg.get("quotes") or [""]
    rotate_mins = max(1, int(bio_cfg.get("quote_rotate_minutes", 10)))
    epoch_minutes = int(dt.timestamp() // 60)
    quote_idx = (epoch_minutes // rotate_mins) % len(quotes)
    quote = str(quotes[quote_idx])

    context = {
        "time": format_time_text(dt, clock_cfg),
        "time_plain": format_time_text(dt, {**clock_cfg, "style": "plain"}),
        "date": dt.strftime("%d %b"),
        "day": dt.strftime("%a"),
        "tz": tz_info.name,
        "region": tz_info.region_label,
        "abbr": dt.tzname() or tz_info.region_label,
        "emoji": dynamic_clock_emoji(dt),
        "quote": quote,
    }
    try:
        rendered = template.format(**context)
    except (KeyError, ValueError):
        rendered = f"{context['emoji']} {context['time']} ({context['region']})"

    max_len = int(bio_cfg.get("max_length", DEFAULT_MAX_BIO_LEN))
    return truncate_text(rendered.strip(), max_len)
