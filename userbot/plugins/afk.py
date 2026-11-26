"""AFK (Away From Keyboard) auto-reply plugin with cooldown and auto-disable."""

from __future__ import annotations

import time
from datetime import datetime, timezone

from telethon import events

from . import AppContext


def format_elapsed(seconds: float) -> str:
    """Format elapsed seconds into a compact string like '1h 12m 5s'."""
    total = max(0, int(seconds))
    days, rem = divmod(total, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, secs = divmod(rem, 60)
    parts: list[str] = []
    if days:
        parts.append(f"{days}d")
    if hours:
        parts.append(f"{hours}h")
    if minutes:
        parts.append(f"{minutes}m")
    if secs or not parts:
        parts.append(f"{secs}s")
    return " ".join(parts)


def register(ctx: AppContext) -> None:
    """Register `.afk` command, incoming auto-responder, and auto-return handler."""
    client = ctx.client
    last_replied_by_chat: dict[int, float] = {}

    @client.on(events.NewMessage(outgoing=True, pattern=ctx.cmd_pattern("afk")))
    async def afk_cmd(event: events.NewMessage.Event) -> None:
        raw_arg = (event.pattern_match.group(1) or "").strip()
        lowered = raw_arg.lower()

        if lowered == "off":
            ctx.store.update("afk", enabled=False, reason="", since=None)
            last_replied_by_chat.clear()
            await event.edit("👋 **AFK mode disabled.**")
            return

        if lowered.startswith("autooff "):
            choice = lowered.split(None, 1)[1].strip()
            if choice in {"on", "true", "1"}:
                ctx.store.update("afk", auto_off_on_message=True)
                await event.edit("✅ AFK will automatically disable when you send a message.")
            elif choice in {"off", "false", "0"}:
                ctx.store.update("afk", auto_off_on_message=False)
                await event.edit("🔒 AFK will stay active until you run `.afk off`.")
            else:
                await event.edit(f"❌ Usage: `{ctx.cmd_prefix}afk autooff on|off`")
            return

        if lowered.startswith("cooldown "):
            try:
                secs = int(lowered.split(None, 1)[1].strip())
                if secs < 10:
                    raise ValueError
            except ValueError:
                await event.edit("❌ Cooldown must be an integer >= 10 seconds.")
                return
            ctx.store.update("afk", cooldown_seconds=secs)
            await event.edit(f"⏱️ AFK per-chat reply cooldown set to `{secs}s`.")
            return

        if lowered == "status":
            afk_cfg = ctx.store.get("afk")
            state = "ON" if afk_cfg.get("enabled") else "OFF"
            reason = afk_cfg.get("reason") or "(none)"
            await event.edit(
                f"💤 **AFK Status:** `{state}`\n"
                f"• **Reason:** {reason}\n"
                f"• **Auto-off:** `{'ON' if afk_cfg.get('auto_off_on_message', True) else 'OFF'}`\n"
                f"• **Cooldown:** `{afk_cfg.get('cooldown_seconds', 300)}s`"
            )
            return

        now_iso = datetime.now(timezone.utc).isoformat()
        ctx.store.update("afk", enabled=True, reason=raw_arg, since=now_iso)
        last_replied_by_chat.clear()
        reason_line = f"\n**Reason:** {raw_arg}" if raw_arg else ""
        await event.edit(f"💤 **AFK mode enabled.**{reason_line}")

    @client.on(events.NewMessage(incoming=True))
    async def afk_incoming_listener(event: events.NewMessage.Event) -> None:
        afk_cfg = ctx.store.get("afk")
        if not afk_cfg.get("enabled"):
            return

        # Reply only to private DMs or direct replies/mentions in groups
        if not (event.is_private or event.mentioned):
            return

        sender = await event.get_sender()
        if sender and getattr(sender, "bot", False):
            return

        chat_id = event.chat_id
        if chat_id is None:
            return

        now_mono = time.monotonic()
        cooldown = int(afk_cfg.get("cooldown_seconds", 300))
        if (now_mono - last_replied_by_chat.get(chat_id, 0.0)) < cooldown:
            return

        since_str = afk_cfg.get("since")
        elapsed_text = ""
        if since_str:
            try:
                since_dt = datetime.fromisoformat(since_str)
                elapsed_text = format_elapsed(
                    (datetime.now(timezone.utc) - since_dt).total_seconds()
                )
            except ValueError:
                elapsed_text = ""

        reason = afk_cfg.get("reason") or ""
        parts = ["💤 **I'm currently AFK**"]
        if elapsed_text:
            parts[0] += f" (since `{elapsed_text}` ago)"
        parts[0] += "."
        if reason:
            parts.append(f"**Reason:** {reason}")

        reply_msg = await event.reply("\n".join(parts))
        ctx.bot_sent_ids.append(reply_msg.id)
        last_replied_by_chat[chat_id] = now_mono

    @client.on(events.NewMessage(outgoing=True))
    async def afk_auto_off_listener(event: events.NewMessage.Event) -> None:
        if event.id in ctx.bot_sent_ids:
            return
        text = (event.raw_text or "").strip()
        if text.startswith(ctx.cmd_prefix):
            return

        afk_cfg = ctx.store.get("afk")
        if not (afk_cfg.get("enabled") and afk_cfg.get("auto_off_on_message", True)):
            return

        since_str = afk_cfg.get("since")
        elapsed_text = ""
        if since_str:
            try:
                since_dt = datetime.fromisoformat(since_str)
                elapsed_text = format_elapsed(
                    (datetime.now(timezone.utc) - since_dt).total_seconds()
                )
            except ValueError:
                pass

        ctx.store.update("afk", enabled=False, reason="", since=None)
        last_replied_by_chat.clear()
        suffix = f" (away `{elapsed_text}`)" if elapsed_text else ""
        notice = await client.send_message("me", f"👋 AFK auto-disabled{suffix}.")
        ctx.bot_sent_ids.append(notice.id)
