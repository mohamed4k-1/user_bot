"""Utility commands: .alive, .ping, .type, .save, .purge, .antidelete, .help."""

from __future__ import annotations

import asyncio
import html
import os
import tempfile
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any

from telethon import events
from telethon.errors import FloodWaitError

from ..clock_formatter import build_profile_names
from . import AppContext
from .afk import format_elapsed


@dataclass
class CachedMessage:
    """Minimal snapshot of an incoming private message for anti-delete/edit logs."""

    chat_id: int
    sender_name: str
    text: str
    has_media: bool


def register(ctx: AppContext) -> None:
    """Register utility commands and optional DM anti-delete/edit logger."""
    client = ctx.client
    p = ctx.cmd_prefix
    dm_cache: OrderedDict[int, CachedMessage] = OrderedDict()

    @client.on(events.NewMessage(outgoing=True, pattern=ctx.cmd_pattern("ping", has_args=False)))
    async def ping_handler(event: events.NewMessage.Event) -> None:
        start = time.perf_counter()
        await event.edit("🏓 **Pinging...**")
        elapsed_ms = (time.perf_counter() - start) * 1000
        await event.edit(f"🏓 **Pong!** `{elapsed_ms:.1f} ms`")

    @client.on(events.NewMessage(outgoing=True, pattern=ctx.cmd_pattern("alive", has_args=False)))
    async def alive_handler(event: events.NewMessage.Event) -> None:
        uptime = format_elapsed(time.monotonic() - ctx.started_at)
        clock_cfg = ctx.store.get("clock")
        bio_cfg = ctx.store.get("bio")
        afk_cfg = ctx.store.get("afk")
        ad_cfg = ctx.store.get("antidelete")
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

        await event.edit(
            "⚡ **Telegram Account Manager is Online**\n"
            f"• **Uptime:** `{uptime}`\n"
            f"• **Region:** `{resolved.name}` (`{resolved.source}`)\n"
            f"• **Live Clock:** `{'ON' if clock_cfg.get('enabled') else 'OFF'}` (`{first}` `{last}`)\n"
            f"• **Dynamic Bio:** `{'ON' if bio_cfg.get('enabled') else 'OFF'}`\n"
            f"• **AFK Mode:** `{'ON' if afk_cfg.get('enabled') else 'OFF'}`\n"
            f"• **Anti-Delete:** `{'ON' if ad_cfg.get('enabled') else 'OFF'}`\n\n"
            f"Type `{p}help` for all commands."
        )

    @client.on(events.NewMessage(outgoing=True, pattern=ctx.cmd_pattern("type")))
    async def type_handler(event: events.NewMessage.Event) -> None:
        text = (event.pattern_match.group(1) or "").strip()
        if not text:
            await event.edit(f"❌ Usage: `{p}type <message>`")
            return

        # Keep total edit count bounded (~15 steps) to avoid FloodWait
        step = max(1, len(text) // 15)
        cursor = "▌"
        for idx in range(step, len(text), step):
            try:
                await event.edit(text[:idx] + cursor)
                await asyncio.sleep(0.18)
            except FloodWaitError as exc:
                await asyncio.sleep(exc.seconds + 1)
                break
        await event.edit(text)

    @client.on(events.NewMessage(outgoing=True, pattern=ctx.cmd_pattern("save", has_args=False)))
    async def save_handler(event: events.NewMessage.Event) -> None:
        if not event.is_reply:
            await event.edit(f"❌ Reply to a message with `{p}save` to store it in Saved Messages.")
            return

        target = await event.get_reply_message()
        if target is None:
            await event.edit("❌ Could not access the replied message.")
            return

        try:
            # Handle self-destruct / protected TTL media by downloading & re-uploading
            if target.media and getattr(target.media, "ttl_seconds", None):
                with tempfile.TemporaryDirectory(prefix="tg_save_") as tmpdir:
                    file_path = await client.download_media(target, file=tmpdir)
                    if file_path and os.path.exists(file_path):
                        caption = target.text or "💾 Saved TTL media"
                        sent = await client.send_file("me", file_path, caption=caption)
                        ctx.bot_sent_ids.append(sent.id)
                    else:
                        await event.edit("❌ Could not download that media.")
                        return
            else:
                sent = await target.forward_to("me")
                if isinstance(sent, list):
                    for item in sent:
                        ctx.bot_sent_ids.append(item.id)
                elif sent is not None:
                    ctx.bot_sent_ids.append(sent.id)
            await event.edit("💾 **Saved to Saved Messages.**")
            await asyncio.sleep(1.5)
            await event.delete()
        except Exception as exc:
            await event.edit(f"❌ Failed to save message: `{exc}`")

    @client.on(events.NewMessage(outgoing=True, pattern=ctx.cmd_pattern("purge")))
    async def purge_handler(event: events.NewMessage.Event) -> None:
        raw_arg = (event.pattern_match.group(1) or "").strip()
        msg_ids: list[int] = [event.id]

        if event.is_reply:
            reply_id = event.reply_to_msg_id
            async for msg in client.iter_messages(event.chat_id, min_id=reply_id - 1, max_id=event.id):
                if msg.out or event.is_private:
                    msg_ids.append(msg.id)
        elif raw_arg:
            try:
                count = int(raw_arg)
                if not 1 <= count <= 200:
                    raise ValueError
            except ValueError:
                await event.edit(f"❌ Usage: reply with `{p}purge` or `{p}purge <1..200>`")
                return
            async for msg in client.iter_messages(event.chat_id, from_user="me", limit=count + 1):
                msg_ids.append(msg.id)
        else:
            await event.edit(f"❌ Reply to a starting message with `{p}purge` or pass a count (`{p}purge 10`).")
            return

        unique_ids = list(dict.fromkeys(msg_ids))
        deleted = 0
        for i in range(0, len(unique_ids), 100):
            chunk = unique_ids[i : i + 100]
            await client.delete_messages(event.chat_id, chunk)
            deleted += len(chunk)

        notice = await client.send_message(event.chat_id, f"🧹 Purged `{max(0, deleted - 1)}` message(s).")
        ctx.bot_sent_ids.append(notice.id)
        await asyncio.sleep(2.0)
        await notice.delete()

    @client.on(events.NewMessage(outgoing=True, pattern=ctx.cmd_pattern("antidelete")))
    async def antidelete_cmd(event: events.NewMessage.Event) -> None:
        raw_arg = (event.pattern_match.group(1) or "").strip().lower()
        cfg = ctx.store.get("antidelete")

        if not raw_arg or raw_arg == "status":
            await event.edit(
                "🛡️ **Anti-Delete / Edit Logger (DMs)**\n"
                f"• **Enabled:** `{'ON' if cfg.get('enabled') else 'OFF'}`\n"
                f"• **Log Edits:** `{'ON' if cfg.get('log_edits', True) else 'OFF'}`\n"
                f"• **Cached Messages:** `{len(dm_cache)}/{cfg.get('max_cache', 500)}`\n\n"
                f"Usage: `{p}antidelete on|off`, `{p}antidelete edits on|off`"
            )
            return

        if raw_arg in {"on", "enable"}:
            ctx.store.update("antidelete", enabled=True)
            await event.edit("🛡️ **DM Anti-Delete enabled.** Deleted/edited DMs will be logged to Saved Messages.")
            return

        if raw_arg in {"off", "disable"}:
            ctx.store.update("antidelete", enabled=False)
            dm_cache.clear()
            await event.edit("🛑 **DM Anti-Delete disabled.**")
            return

        if raw_arg in {"edits on", "edit on"}:
            ctx.store.update("antidelete", log_edits=True)
            await event.edit("✏️ DM edit logging **enabled**.")
            return

        if raw_arg in {"edits off", "edit off"}:
            ctx.store.update("antidelete", log_edits=False)
            await event.edit("✏️ DM edit logging **disabled**.")
            return

        await event.edit(f"❌ Usage: `{p}antidelete on|off|status|edits on|edits off`")

    @client.on(events.NewMessage(incoming=True))
    async def antidelete_cache_incoming(event: events.NewMessage.Event) -> None:
        if not event.is_private:
            return
        cfg = ctx.store.get("antidelete")
        if not cfg.get("enabled"):
            return

        sender = await event.get_sender()
        if sender and getattr(sender, "bot", False):
            return

        sender_name = "Unknown"
        if sender is not None:
            parts = [getattr(sender, "first_name", "") or "", getattr(sender, "last_name", "") or ""]
            sender_name = " ".join(part for part in parts if part).strip() or getattr(sender, "username", None) or str(sender.id)

        dm_cache[event.id] = CachedMessage(
            chat_id=event.chat_id,
            sender_name=sender_name,
            text=event.raw_text or "",
            has_media=bool(event.media),
        )
        max_cache = max(50, int(cfg.get("max_cache", 500)))
        while len(dm_cache) > max_cache:
            dm_cache.popitem(last=False)

    @client.on(events.MessageEdited(incoming=True))
    async def antidelete_on_edit(event: events.MessageEdited.Event) -> None:
        if not event.is_private:
            return
        cfg = ctx.store.get("antidelete")
        if not (cfg.get("enabled") and cfg.get("log_edits", True)):
            return
        cached = dm_cache.get(event.id)
        if cached is None:
            return
        new_text = event.raw_text or ""
        if new_text == cached.text:
            return
        old_safe = html.escape(cached.text or "(empty)")
        new_safe = html.escape(new_text or "(empty)")
        who = html.escape(cached.sender_name)
        sent = await client.send_message(
            "me",
            f"✏️ <b>Edited DM</b> from <b>{who}</b>:\n"
            f"<b>Before:</b> <code>{old_safe}</code>\n"
            f"<b>After:</b> <code>{new_safe}</code>",
            parse_mode="html",
        )
        ctx.bot_sent_ids.append(sent.id)
        cached.text = new_text

    @client.on(events.MessageDeleted())
    async def antidelete_on_delete(event: events.MessageDeleted.Event) -> None:
        cfg = ctx.store.get("antidelete")
        if not cfg.get("enabled"):
            return
        for msg_id in event.deleted_ids:
            cached = dm_cache.pop(msg_id, None)
            if cached is None:
                continue
            who = html.escape(cached.sender_name)
            body = html.escape(cached.text or ("(media message)" if cached.has_media else "(empty)"))
            sent = await client.send_message(
                "me",
                f"🗑️ <b>Deleted DM</b> from <b>{who}</b>:\n<code>{body}</code>",
                parse_mode="html",
            )
            ctx.bot_sent_ids.append(sent.id)

    @client.on(events.NewMessage(outgoing=True, pattern=ctx.cmd_pattern("help")))
    async def help_handler(event: events.NewMessage.Event) -> None:
        topic = (event.pattern_match.group(1) or "").strip().lower()
        sections: dict[str, str] = {
            "clock": (
                "🕒 **Clock Commands**\n"
                f"• `{p}clock` / `{p}clock status` — Current settings & preview\n"
                f"• `{p}clock on` / `{p}clock off` — Enable or restore original name\n"
                f"• `{p}clock place last|first` — Show clock in Last Name or First Name\n"
                f"• `{p}clock styles` — Preview all digit fonts\n"
                f"• `{p}clock style <name>` — e.g. `filled`, `circled`, `bold`, `sans`, `double`, `mono`\n"
                f"• `{p}clock frames` / `{p}clock frame <name>` — Decorative borders (`corner`, `double`, `box`, `dots`, `spark`)\n"
                f"• `{p}clock format 24h|12h` & `{p}clock ampm on|off`\n"
                f"• `{p}clock emoji auto|static|none|<emoji>`\n"
                f"• `{p}clock prefix <text|none>` & `{p}clock suffix <text|none>`\n"
                f"• `{p}clock name <text|reset>` — Override First Name\n"
                f"• `{p}clock tzbadge on|off` — Show timezone abbr like `(EET)`"
            ),
            "tz": (
                "🌍 **Region & Timezone Commands**\n"
                f"• `{p}tz` — Show current detected region & time\n"
                f"• `{p}tz auto` — Follow Android device timezone automatically\n"
                f"• `{p}tz ip` — Detect region from IP address\n"
                f"• `{p}tz <city/zone>` — Manual override (`{p}tz cairo`, `{p}tz london`, `{p}tz UTC+3`)\n"
                f"• `{p}tz search <query>` — Find IANA timezone names"
            ),
            "bio": (
                "📝 **Dynamic Bio Commands**\n"
                f"• `{p}bio` / `{p}bio status` — Preview current bio\n"
                f"• `{p}bio on` / `{p}bio off` — Enable or restore original bio\n"
                f"• `{p}bio template <text>` — Uses `{{time}}`, `{{date}}`, `{{region}}`, `{{emoji}}`, `{{quote}}`\n"
                f"• `{p}bio quotes q1 | q2 | q3` — Set rotating quotes\n"
                f"• `{p}bio rotate <mins>` — Quote rotation interval\n"
                f"• `{p}bio maxlen <70|140>` — Standard (70) or Premium (140)"
            ),
            "afk": (
                "💤 **AFK Commands**\n"
                f"• `{p}afk [reason]` — Turn on AFK auto-reply\n"
                f"• `{p}afk off` — Turn off AFK\n"
                f"• `{p}afk autooff on|off` — Auto-disable when you message someone\n"
                f"• `{p}afk cooldown <seconds>` — Per-chat auto-reply cooldown"
            ),
            "utils": (
                "🛠️ **Account & Chat Utilities**\n"
                f"• `{p}alive` — Bot status, uptime, and region\n"
                f"• `{p}ping` — Measure Telegram latency\n"
                f"• `{p}type <text>` — Typewriter animation\n"
                f"• `{p}save` — Reply to save/forward message (or TTL media) to Saved Messages\n"
                f"• `{p}purge [count]` — Delete your recent messages\n"
                f"• `{p}antidelete on|off|status` — Log deleted/edited DMs to Saved Messages"
            ),
        }

        if topic in sections:
            await event.edit(sections[topic])
            return

        await event.edit(
            "🤖 **Telegram Account Manager — Commands**\n\n"
            + "\n\n".join(sections.values())
        )
