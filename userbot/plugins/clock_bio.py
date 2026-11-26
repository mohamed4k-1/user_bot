"""Commands for live profile clock, timezone/region switching, and dynamic bio."""

from __future__ import annotations

import shlex
from datetime import datetime

from telethon import events
from telethon.errors import FloodWaitError

from ..clock_formatter import (
    CLOCK_FRAMES,
    DIGIT_STYLES,
    build_bio_text,
    build_profile_names,
    stylize_digits,
)
from ..timezone_utils import resolve_timezone_name, suggest_timezones
from . import AppContext


def _parse_bool_toggle(value: str) -> bool | None:
    lowered = value.strip().lower()
    if lowered in {"on", "enable", "enabled", "true", "1", "yes"}:
        return True
    if lowered in {"off", "disable", "disabled", "false", "0", "no"}:
        return False
    return None


def _split_subcommand(arg_str: str) -> tuple[str, str]:
    parts = arg_str.strip().split(None, 1)
    if not parts:
        return "", ""
    if len(parts) == 1:
        return parts[0].lower(), ""
    return parts[0].lower(), parts[1].strip()


async def _apply_profile_now(ctx: AppContext) -> str | None:
    """Trigger immediate profile sync and return an optional FloodWait notice."""
    try:
        await ctx.profile_manager.sync_once()
        ctx.profile_manager.trigger_refresh()
        return None
    except FloodWaitError as exc:
        ctx.profile_manager.trigger_refresh()
        return f"⏳ Saved! Telegram rate-limit active; profile will refresh in ~{exc.seconds}s."


def _format_clock_status(ctx: AppContext) -> str:
    clock_cfg = ctx.store.get("clock")
    tz_cfg = ctx.store.get("timezone")
    backup = ctx.store.get("profile_backup")
    now_dt, resolved = ctx.tz_detector.current_time(
        mode=tz_cfg.get("mode", "auto"),
        manual_tz=tz_cfg.get("manual_tz", ""),
        fallback_tz=tz_cfg.get("fallback_tz", "UTC"),
    )
    first, last = build_profile_names(
        now_dt,
        resolved,
        clock_cfg,
        orig_first_name=backup.get("first_name", "YourName"),
        orig_last_name=backup.get("last_name", ""),
    )
    p = ctx.cmd_prefix
    return (
        "🕒 **Live Clock Settings**\n"
        f"• **Enabled:** `{'ON' if clock_cfg.get('enabled') else 'OFF'}`\n"
        f"• **Placement:** `{clock_cfg.get('place')}`\n"
        f"• **Digit Style:** `{clock_cfg.get('style')}`\n"
        f"• **Format:** `{'24h' if clock_cfg.get('format_24h') else '12h'}`"
        + ("" if clock_cfg.get("format_24h") else f" (`AM/PM {'ON' if clock_cfg.get('show_ampm', True) else 'OFF'}`)")
        + "\n"
        f"• **Emoji Mode:** `{clock_cfg.get('emoji_mode')}`\n"
        f"• **Prefix / Suffix:** `{clock_cfg.get('prefix') or '(none)'}` / `{clock_cfg.get('suffix') or '(none)'}`\n"
        f"• **TZ Badge:** `{'ON' if clock_cfg.get('show_tz_abbr') else 'OFF'}`\n"
        f"• **Region:** `{resolved.name}` (`{resolved.source}`)\n"
        f"• **Preview:** `{first}` `{last}`\n\n"
        f"Tip: `{p}clock styles` to preview all digit fonts."
    )


def register(ctx: AppContext) -> None:
    """Register `.clock`, `.tz`, and `.bio` command handlers."""
    client = ctx.client
    p = ctx.cmd_prefix

    @client.on(events.NewMessage(outgoing=True, pattern=ctx.cmd_pattern("clock")))
    async def clock_handler(event: events.NewMessage.Event) -> None:
        raw_args = (event.pattern_match.group(1) or "").strip()
        if not raw_args or raw_args.lower() == "status":
            await event.edit(_format_clock_status(ctx))
            return

        sub, rest = _split_subcommand(raw_args)

        if sub in {"on", "enable"}:
            was_enabled = bool(ctx.store.get("clock", "enabled"))
            if not was_enabled:
                await ctx.profile_manager.capture_original_profile(force_name=True)
            ctx.store.update("clock", enabled=True)
            warn = await _apply_profile_now(ctx)
            msg = "✅ **Live Clock enabled.**"
            if warn:
                msg += f"\n{warn}"
            await event.edit(msg)
            return

        if sub in {"off", "disable"}:
            ctx.store.update("clock", enabled=False)
            ctx.profile_manager.trigger_refresh()
            try:
                await ctx.profile_manager.restore_name()
                await event.edit("🛑 **Live Clock disabled** and original name restored.")
            except FloodWaitError as exc:
                await event.edit(
                    f"🛑 **Live Clock disabled.** Original name restore delayed by Telegram ({exc.seconds}s)."
                )
            return

        if sub == "styles":
            sample = datetime.now().strftime("%H:%M")
            lines = ["🎨 **Available Digit Styles:**"]
            for name in DIGIT_STYLES:
                lines.append(f"• `{name}` → `{stylize_digits(sample, name)}`")
            lines.append(f"\nUse `{p}clock style <name>` to apply.")
            await event.edit("\n".join(lines))
            return

        if sub == "style":
            choice = rest.lower()
            if choice not in DIGIT_STYLES:
                await event.edit(
                    f"❌ Unknown style `{rest}`.\nAvailable: `{', '.join(DIGIT_STYLES)}`"
                )
                return
            ctx.store.update("clock", style=choice)
            warn = await _apply_profile_now(ctx)
            await event.edit(f"🎨 Clock digit style set to `{choice}`." + (f"\n{warn}" if warn else ""))
            return

        if sub == "place":
            mapping = {"last": "last_name", "last_name": "last_name", "first": "first_name", "first_name": "first_name"}
            target = mapping.get(rest.lower())
            if not target:
                await event.edit(f"❌ Usage: `{p}clock place last` or `{p}clock place first`")
                return
            ctx.store.update("clock", place=target)
            warn = await _apply_profile_now(ctx)
            await event.edit(f"📍 Clock placement set to `{target}`." + (f"\n{warn}" if warn else ""))
            return

        if sub == "format":
            lowered = rest.lower()
            if lowered in {"24", "24h"}:
                ctx.store.update("clock", format_24h=True)
                label = "24-hour"
            elif lowered in {"12", "12h"}:
                ctx.store.update("clock", format_24h=False)
                label = "12-hour"
            else:
                await event.edit(f"❌ Usage: `{p}clock format 24h` or `{p}clock format 12h`")
                return
            warn = await _apply_profile_now(ctx)
            await event.edit(f"🕰️ Clock format set to `{label}`." + (f"\n{warn}" if warn else ""))
            return

        if sub == "emoji":
            if not rest:
                await event.edit(
                    f"❌ Usage: `{p}clock emoji auto|static|none|<custom_emoji>`"
                )
                return
            lowered = rest.lower()
            if lowered in {"auto", "static", "none"}:
                ctx.store.update("clock", emoji_mode=lowered)
            else:
                ctx.store.update("clock", emoji_mode=rest)
            warn = await _apply_profile_now(ctx)
            await event.edit(f"⏰ Clock emoji set to `{rest}`." + (f"\n{warn}" if warn else ""))
            return

        if sub == "prefix":
            new_prefix = "" if rest.lower() in {"none", "clear", "off"} else rest
            ctx.store.update("clock", prefix=new_prefix)
            warn = await _apply_profile_now(ctx)
            await event.edit(
                f"✏️ Clock prefix set to `{new_prefix or '(none)'}`."
                + (f"\n{warn}" if warn else "")
            )
            return

        if sub == "suffix":
            new_suffix = "" if rest.lower() in {"none", "clear", "off"} else rest
            ctx.store.update("clock", suffix=new_suffix)
            warn = await _apply_profile_now(ctx)
            await event.edit(
                f"✏️ Clock suffix set to `{new_suffix or '(none)'}`."
                + (f"\n{warn}" if warn else "")
            )
            return

        if sub == "frames":
            lines = ["🖼️ **Available Clock Frames:**"]
            for name, (pre, suf) in CLOCK_FRAMES.items():
                sample = f"{pre} ❼:❹❺ {suf}".strip()
                lines.append(f"• `{name}` → `{sample}`")
            lines.append(f"\nUse `{p}clock frame <name>` to apply.")
            await event.edit("\n".join(lines))
            return

        if sub == "frame":
            choice = rest.lower()
            if choice not in CLOCK_FRAMES:
                await event.edit(
                    f"❌ Unknown frame `{rest}`.\nAvailable: `{', '.join(CLOCK_FRAMES)}`"
                )
                return
            pre, suf = CLOCK_FRAMES[choice]
            ctx.store.update("clock", prefix=pre, suffix=suf)
            warn = await _apply_profile_now(ctx)
            await event.edit(
                f"🖼️ Clock frame set to `{choice}`." + (f"\n{warn}" if warn else "")
            )
            return

        if sub == "ampm":
            toggle = _parse_bool_toggle(rest)
            if toggle is None:
                await event.edit(f"❌ Usage: `{p}clock ampm on|off`")
                return
            ctx.store.update("clock", show_ampm=toggle)
            warn = await _apply_profile_now(ctx)
            await event.edit(
                f"🕒 AM/PM label `{'ON' if toggle else 'OFF'}`."
                + (f"\n{warn}" if warn else "")
            )
            return

        if sub == "name":
            new_name = "" if rest.lower() in {"auto", "reset", "clear"} else rest
            ctx.store.update("clock", base_first_name=new_name)
            warn = await _apply_profile_now(ctx)
            await event.edit(
                f"👤 Base first name set to `{new_name or '(original Telegram name)'}`."
                + (f"\n{warn}" if warn else "")
            )
            return

        if sub == "tzbadge":
            toggle = _parse_bool_toggle(rest)
            if toggle is None:
                await event.edit(f"❌ Usage: `{p}clock tzbadge on|off`")
                return
            ctx.store.update("clock", show_tz_abbr=toggle)
            warn = await _apply_profile_now(ctx)
            await event.edit(
                f"🏷️ Timezone badge `{'ON' if toggle else 'OFF'}`."
                + (f"\n{warn}" if warn else "")
            )
            return

        await event.edit(
            f"❓ Unknown clock subcommand `{sub}`.\n"
            f"Try `{p}clock status`, `{p}clock on|off`, `{p}clock place last|first`, "
            f"`{p}clock style <name>`, `{p}clock format 12h|24h`, `{p}clock emoji auto|none|⏰`, "
            f"`{p}clock prefix <text|none>`, `{p}clock name <text|reset>`."
        )

    @client.on(events.NewMessage(outgoing=True, pattern=ctx.cmd_pattern("tz")))
    async def tz_handler(event: events.NewMessage.Event) -> None:
        raw_args = (event.pattern_match.group(1) or "").strip()
        tz_cfg = ctx.store.get("timezone")

        if not raw_args:
            now_dt, resolved = ctx.tz_detector.current_time(
                mode=tz_cfg.get("mode", "auto"),
                manual_tz=tz_cfg.get("manual_tz", ""),
                fallback_tz=tz_cfg.get("fallback_tz", "UTC"),
            )
            await event.edit(
                "🌍 **Timezone & Region**\n"
                f"• **Mode:** `{tz_cfg.get('mode', 'auto')}`\n"
                f"• **Active Zone:** `{resolved.name}` (`{resolved.source}`)\n"
                f"• **Local Time:** `{now_dt.strftime('%Y-%m-%d %H:%M:%S %Z')}`\n\n"
                f"Commands:\n"
                f"• `{p}tz auto` — Follow Android phone region automatically\n"
                f"• `{p}tz ip` — Detect from IP address\n"
                f"• `{p}tz <city/zone>` — e.g. `{p}tz cairo`, `{p}tz Europe/London`, `{p}tz UTC+3`\n"
                f"• `{p}tz search <name>` — Search matching timezones"
            )
            return

        lowered = raw_args.lower()
        if lowered == "auto":
            ctx.store.update("timezone", mode="auto")
            ctx.tz_detector.invalidate_cache()
            now_dt, resolved = ctx.tz_detector.current_time(mode="auto")
            warn = await _apply_profile_now(ctx)
            await event.edit(
                f"📍 Timezone mode set to **auto** (`{resolved.name}` via `{resolved.source}`, "
                f"time `{now_dt.strftime('%H:%M')}`)." + (f"\n{warn}" if warn else "")
            )
            return

        if lowered == "ip":
            ctx.store.update("timezone", mode="ip")
            ctx.tz_detector.invalidate_cache()
            now_dt, resolved = ctx.tz_detector.current_time(mode="ip")
            warn = await _apply_profile_now(ctx)
            await event.edit(
                f"🌐 Timezone mode set to **IP** (`{resolved.name}` via `{resolved.source}`, "
                f"time `{now_dt.strftime('%H:%M')}`)." + (f"\n{warn}" if warn else "")
            )
            return

        sub, rest = _split_subcommand(raw_args)
        if sub == "search" and rest:
            matches = suggest_timezones(rest, limit=10)
            if not matches:
                await event.edit(f"❌ No timezones matching `{rest}`.")
                return
            formatted = "\n".join(f"• `{m}`" for m in matches)
            await event.edit(f"🔎 **Timezones matching `{rest}`:**\n{formatted}")
            return

        resolved_pair = resolve_timezone_name(raw_args)
        if resolved_pair is None:
            suggestions = suggest_timezones(raw_args, limit=5)
            hint = (
                "\nDid you mean:\n" + "\n".join(f"• `{s}`" for s in suggestions)
                if suggestions
                else f"\nTry `{p}tz search <city>` or an offset like `UTC+2`."
            )
            await event.edit(f"❌ Could not find timezone `{raw_args}`.{hint}")
            return

        tz_obj, canonical = resolved_pair
        ctx.store.update("timezone", mode="manual", manual_tz=canonical)
        now_dt = datetime.now(tz_obj)
        warn = await _apply_profile_now(ctx)
        await event.edit(
            f"🌍 Region set manually to `{canonical}` (`{now_dt.strftime('%H:%M %Z')}`)."
            + (f"\n{warn}" if warn else "")
        )

    @client.on(events.NewMessage(outgoing=True, pattern=ctx.cmd_pattern("bio")))
    async def bio_handler(event: events.NewMessage.Event) -> None:
        raw_args = (event.pattern_match.group(1) or "").strip()
        bio_cfg = ctx.store.get("bio")
        clock_cfg = ctx.store.get("clock")
        tz_cfg = ctx.store.get("timezone")

        if not raw_args or raw_args.lower() == "status":
            now_dt, resolved = ctx.tz_detector.current_time(
                mode=tz_cfg.get("mode", "auto"),
                manual_tz=tz_cfg.get("manual_tz", ""),
                fallback_tz=tz_cfg.get("fallback_tz", "UTC"),
            )
            preview = build_bio_text(now_dt, resolved, clock_cfg, bio_cfg)
            await event.edit(
                "📝 **Dynamic Bio Settings**\n"
                f"• **Enabled:** `{'ON' if bio_cfg.get('enabled') else 'OFF'}`\n"
                f"• **Template:** `{bio_cfg.get('template')}`\n"
                f"• **Max Length:** `{bio_cfg.get('max_length', 70)}`\n"
                f"• **Quote Rotate:** every `{bio_cfg.get('quote_rotate_minutes', 10)}` min "
                f"({len(bio_cfg.get('quotes', []))} quotes)\n"
                f"• **Preview:** `{preview}`\n\n"
                "Placeholders: `{time}` `{time_plain}` `{date}` `{day}` `{region}` `{tz}` `{abbr}` `{emoji}` `{quote}`"
            )
            return

        sub, rest = _split_subcommand(raw_args)

        if sub in {"on", "enable"}:
            was_enabled = bool(ctx.store.get("bio", "enabled"))
            if not was_enabled:
                await ctx.profile_manager.capture_original_profile(force_bio=True)
            ctx.store.update("bio", enabled=True)
            warn = await _apply_profile_now(ctx)
            await event.edit("✅ **Dynamic Bio enabled.**" + (f"\n{warn}" if warn else ""))
            return

        if sub in {"off", "disable"}:
            ctx.store.update("bio", enabled=False)
            ctx.profile_manager.trigger_refresh()
            try:
                await ctx.profile_manager.restore_bio()
                await event.edit("🛑 **Dynamic Bio disabled** and original bio restored.")
            except FloodWaitError as exc:
                await event.edit(
                    f"🛑 **Dynamic Bio disabled.** Bio restore delayed by Telegram ({exc.seconds}s)."
                )
            return

        if sub == "template":
            if not rest:
                await event.edit(
                    f"❌ Usage: `{p}bio template {{emoji}} {{time}} ({{region}}) • {{quote}}`"
                )
                return
            ctx.store.update("bio", template=rest)
            warn = await _apply_profile_now(ctx)
            await event.edit(f"📝 Bio template updated to:\n`{rest}`" + (f"\n{warn}" if warn else ""))
            return

        if sub == "quotes":
            if not rest:
                quotes = bio_cfg.get("quotes", [])
                listed = "\n".join(f"{i+1}. {q}" for i, q in enumerate(quotes)) or "(none)"
                await event.edit(f"💬 **Current Quotes:**\n{listed}\n\nSet with `{p}bio quotes q1 | q2 | q3`")
                return
            quotes = [q.strip() for q in rest.split("|") if q.strip()]
            if not quotes:
                await event.edit("❌ Provide at least one non-empty quote separated by `|`.")
                return
            ctx.store.update("bio", quotes=quotes)
            warn = await _apply_profile_now(ctx)
            await event.edit(f"💬 Saved `{len(quotes)}` rotating quote(s)." + (f"\n{warn}" if warn else ""))
            return

        if sub == "rotate":
            try:
                mins = int(shlex.split(rest)[0])
                if mins < 1:
                    raise ValueError
            except (ValueError, IndexError):
                await event.edit(f"❌ Usage: `{p}bio rotate <minutes>` (e.g. `{p}bio rotate 10`)")
                return
            ctx.store.update("bio", quote_rotate_minutes=mins)
            warn = await _apply_profile_now(ctx)
            await event.edit(f"🔄 Quote rotation set to every `{mins}` min." + (f"\n{warn}" if warn else ""))
            return

        if sub == "maxlen":
            try:
                limit = int(shlex.split(rest)[0])
                if not 10 <= limit <= 140:
                    raise ValueError
            except (ValueError, IndexError):
                await event.edit("❌ Provide a bio length limit between 10 and 140 (70 standard, 140 Premium).")
                return
            ctx.store.update("bio", max_length=limit)
            warn = await _apply_profile_now(ctx)
            await event.edit(f"📏 Bio max length set to `{limit}`." + (f"\n{warn}" if warn else ""))
            return

        await event.edit(
            f"❓ Unknown bio subcommand `{sub}`.\n"
            f"Try `{p}bio status`, `{p}bio on|off`, `{p}bio template <text>`, "
            f"`{p}bio quotes q1 | q2`, `{p}bio rotate <mins>`, `{p}bio maxlen <70|140>`."
        )
