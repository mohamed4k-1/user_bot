#!/usr/bin/env python3
"""Interactive setup wizard for Telegram Account Manager Userbot."""

from __future__ import annotations

import asyncio
import os
from datetime import datetime
from pathlib import Path

from userbot.auth import build_telegram_client, interactive_login
from userbot.clock_formatter import DIGIT_STYLES, build_profile_names, stylize_digits
from userbot.config import BASE_DIR, DEFAULT_ENV_PATH, SettingsStore
from userbot.timezone_utils import TimezoneDetector, resolve_timezone_name


def _prompt(label: str, default: str = "") -> str:
    suffix = f" [{default}]" if default else ""
    raw = input(f"{label}{suffix}: ").strip()
    return raw if raw else default


def _write_env_file(
    env_path: Path,
    api_id: int,
    api_hash: str,
    session_name: str,
    cmd_prefix: str,
) -> None:
    content = (
        f"API_ID={api_id}\n"
        f"API_HASH={api_hash}\n"
        f"SESSION_NAME={session_name}\n"
        f"CMD_PREFIX={cmd_prefix}\n"
        "DEFAULT_TIMEZONE=\n"
    )
    env_path.write_text(content, encoding="utf-8")
    os.chmod(env_path, 0o600)


async def _authorize_session(api_id: int, api_hash: str, session_path: Path) -> None:
    print("\n--- Telegram Login ---")
    print("You will be asked for your phone number (with country code, e.g. +2010...)")
    print("and the verification code sent to your Telegram app.\n")
    client = build_telegram_client(session_path, api_id, api_hash)
    await interactive_login(client)
    me = await client.get_me()
    print(f"\nAuthenticated successfully as: {me.first_name} (id={me.id})")
    await client.disconnect()


def main() -> None:
    """Guide the user through API keys, clock preferences, and Telegram login."""
    print("=" * 58)
    print("  Telegram Account Manager — Interactive Setup Wizard")
    print("=" * 58)
    print(
        "\nStep 1: Get your Telegram API credentials (one-time):\n"
        "  1. Open https://my.telegram.org in your browser\n"
        "  2. Log in with your phone number & confirmation code\n"
        "  3. Go to 'API development tools' and create an app\n"
        "     (App title & short name can be anything, e.g. 'MyClockBot')\n"
        "  4. Copy your App api_id (numbers) and App api_hash (text)\n"
    )

    while True:
        raw_id = _prompt("Enter your API_ID")
        try:
            api_id = int(raw_id)
            break
        except ValueError:
            print("API_ID must be a number (e.g. 12345678). Please try again.")

    while True:
        api_hash = _prompt("Enter your API_HASH")
        if len(api_hash) >= 16:
            break
        print("API_HASH looks too short. Please paste the full string from my.telegram.org.")

    cmd_prefix = _prompt("Command prefix", ".")
    session_name = _prompt("Session file name", "my_account")

    _write_env_file(DEFAULT_ENV_PATH, api_id, api_hash, session_name, cmd_prefix)
    print(f"\nSaved credentials to {DEFAULT_ENV_PATH} (permissions 600).")

    # Step 2: Clock & Region preferences
    store = SettingsStore()
    detector = TimezoneDetector()
    detected_dt, detected_tz = detector.current_time(mode="auto")

    print("\nStep 2: Region & Live Clock Customization")
    print(f"  Detected device region: {detected_tz.name} ({detected_dt.strftime('%H:%M')})")
    tz_choice = _prompt(
        "Timezone mode ('auto' to follow your phone region, 'ip', or type a city like 'Cairo'/'London')",
        "auto",
    )
    if tz_choice.lower() in {"auto", "ip"}:
        store.update("timezone", mode=tz_choice.lower(), manual_tz="")
    else:
        resolved = resolve_timezone_name(tz_choice)
        if resolved:
            store.update("timezone", mode="manual", manual_tz=resolved[1])
            print(f"  Set manual timezone: {resolved[1]}")
        else:
            print(f"  Could not match '{tz_choice}'; keeping 'auto' ({detected_tz.name}).")
            store.update("timezone", mode="auto")

    place_in = _prompt("Where to show the clock? ('last' = Last Name, 'first' = First Name)", "last").lower()
    place = "first_name" if place_in.startswith("f") else "last_name"

    sample_hm = datetime.now().strftime("%H:%M")
    print("  Digit styles:", ", ".join(f"{k}={stylize_digits(sample_hm, k)}" for k in DIGIT_STYLES))
    style = _prompt("Choose digit style", "bold").lower()
    if style not in DIGIT_STYLES:
        style = "bold"

    fmt = _prompt("Time format ('24h' or '12h')", "24h").lower()
    format_24h = fmt != "12h"

    prefix = _prompt("Optional text before clock (e.g. '|' or leave blank for none)", "")
    store.update(
        "clock",
        enabled=True,
        place=place,
        style=style,
        format_24h=format_24h,
        prefix=prefix,
    )

    now_dt, final_tz = detector.current_time(
        mode=store.get("timezone", "mode"),
        manual_tz=store.get("timezone", "manual_tz"),
    )
    preview_first, preview_last = build_profile_names(
        now_dt,
        final_tz,
        store.get("clock"),
        orig_first_name="YourName",
        orig_last_name="",
    )
    print(f"\nPreview -> First Name: '{preview_first}' | Last Name: '{preview_last}'")

    login_now = _prompt("\nSign in to Telegram now to create session? (y/n)", "y").lower()
    if login_now.startswith("y"):
        asyncio.run(_authorize_session(api_id, api_hash, BASE_DIR / session_name))
        print("\nSetup complete! Start your userbot anytime with:\n  ./run.sh\n")
    else:
        print("\nSetup saved! Run `./run.sh` whenever you're ready to log in and start.\n")


if __name__ == "__main__":
    main()
