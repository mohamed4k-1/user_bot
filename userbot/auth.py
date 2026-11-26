"""Transparent interactive Telegram userbot login (phone code + QR login)."""

from __future__ import annotations

import asyncio
import getpass
import io
import sys
from pathlib import Path

import qrcode
from telethon import TelegramClient
from telethon.sessions import StringSession
from telethon.errors import (
    FloodWaitError,
    PasswordHashInvalidError,
    PhoneCodeExpiredError,
    PhoneCodeInvalidError,
    PhoneNumberInvalidError,
    RPCError,
    SessionPasswordNeededError,
)
from telethon.tl import types
from telethon.tl.functions.auth import ResendCodeRequest


def build_telegram_client(
    session_path: Path | str,
    api_id: int,
    api_hash: str,
    session_string: str = "",
) -> TelegramClient:
    """Create a Telethon client using a StringSession (cloud) or SQLite session file."""
    cleaned = session_string.strip()
    session: StringSession | str = StringSession(cleaned) if cleaned else str(session_path)
    device = "Cloud Worker" if cleaned else "Termux Android"
    system = "Linux" if cleaned else "Android"
    return TelegramClient(
        session,
        api_id,
        api_hash,
        device_model=device,
        system_version=system,
        app_version="1.0.0",
    )


def render_qr_ascii(url: str) -> str:
    """Render a compact Unicode half-block QR code suitable for terminal screens."""
    qr = qrcode.QRCode(border=1)
    qr.add_data(url)
    qr.make(fit=True)
    buf = io.StringIO()
    qr.print_ascii(out=buf, invert=True)
    return buf.getvalue()


def describe_sent_code(sent_code: types.auth.SentCode) -> str:
    """Return a clear, human-readable explanation of where Telegram sent the code."""
    code_type = getattr(sent_code, "type", None)
    next_type = getattr(sent_code, "next_type", None)
    timeout = getattr(sent_code, "timeout", None)

    if isinstance(code_type, types.auth.SentCodeTypeApp):
        msg = (
            "📩 Telegram sent your login code as an IN-APP MESSAGE.\n"
            "   -> Open your Telegram app and check the official 'Telegram' chat (NOT SMS!)."
        )
    elif isinstance(
        code_type,
        (
            types.auth.SentCodeTypeSms,
            types.auth.SentCodeTypeSmsPhrase,
            types.auth.SentCodeTypeSmsWord,
            types.auth.SentCodeTypeFirebaseSms,
        ),
    ):
        msg = "📱 Telegram sent your login code via SMS to your phone."
    elif isinstance(
        code_type,
        (
            types.auth.SentCodeTypeCall,
            types.auth.SentCodeTypeFlashCall,
            types.auth.SentCodeTypeMissedCall,
        ),
    ):
        msg = "📞 Telegram is calling your phone to deliver the verification code."
    elif isinstance(code_type, types.auth.SentCodeTypeEmailCode):
        pattern = getattr(code_type, "email_pattern", "")
        suffix = f" ({pattern})" if pattern else ""
        msg = f"📧 Telegram sent your login code via Email{suffix}."
    elif isinstance(code_type, types.auth.SentCodeTypeSetUpEmailRequired):
        msg = (
            "⚠️ Telegram requires setting up a login email in your main Telegram app first "
            "before third-party logins can receive codes."
        )
    elif isinstance(code_type, types.auth.SentCodeTypeFragmentSms):
        msg = "💬 Telegram sent your login code via Fragment SMS."
    else:
        msg = f"ℹ️ Telegram sent verification via: {type(code_type).__name__}"

    if next_type is not None:
        wait_hint = f" after ~{timeout}s" if timeout else ""
        msg += f"\n   (Type 'resend' to switch to {type(next_type).__name__}{wait_hint}.)"
    return msg


async def _complete_2fa_login(client: TelegramClient) -> None:
    """Prompt for and verify Telegram 2FA cloud password."""
    while True:
        password = getpass.getpass("Enter your 2FA cloud password: ")
        try:
            await client.sign_in(password=password)
            return
        except PasswordHashInvalidError:
            print("❌ Incorrect 2FA password. Please try again.")


async def qr_login_flow(client: TelegramClient, refresh_seconds: float = 25.0) -> None:
    """Authorize Telegram session via Settings -> Devices -> Link Desktop Device QR scan."""
    print(
        "\n📷 QR Code Login:\n"
        "   In Telegram, go to Settings -> Devices -> Link Desktop Device\n"
        "   and scan the QR code below (pinch-zoom out if it wraps on a small screen).\n"
    )
    qr = await client.qr_login()
    while True:
        print(render_qr_ascii(qr.url))
        print(f"Login URL: {qr.url}")
        print(f"Waiting up to {int(refresh_seconds)}s for QR scan (Ctrl+C to cancel)...\n")
        try:
            await qr.wait(timeout=refresh_seconds)
            print("✅ QR login approved!")
            return
        except asyncio.TimeoutError:
            print("🔄 QR code expired — generating a fresh QR code...\n")
            await qr.recreate()
        except SessionPasswordNeededError:
            await _complete_2fa_login(client)
            return


async def interactive_login(client: TelegramClient) -> None:
    """Connect and interactively authorize a Telegram user session if needed."""
    if not client.is_connected():
        await client.connect()

    if await client.is_user_authorized():
        return

    if not sys.stdin.isatty():
        raise RuntimeError(
            "Telegram session is not authorized and no interactive terminal is attached. "
            "Set SESSION_STRING in your environment variables (run `python export_session.py` locally)."
        )

    while True:
        raw_input = input(
            "Enter your phone number (e.g. +201012345678) or type 'qr' for QR login: "
        ).strip()

        if raw_input.lower() == "qr":
            await qr_login_flow(client)
            return

        phone = raw_input.replace(" ", "").replace("-", "")
        if not phone.startswith("+"):
            print("⚠️ Include '+' and your country code (for example +2010...), or type 'qr'.")
            continue

        try:
            sent = await client.send_code_request(phone)
            break
        except PhoneNumberInvalidError:
            print("❌ Invalid phone number format. Try again with +<country_code><number> or 'qr'.")
        except FloodWaitError as exc:
            print(f"⏳ Telegram rate-limit: please wait {exc.seconds} seconds (or restart and try 'qr').")
            raise
        except RPCError as exc:
            print(f"❌ Telegram refused code request: {exc}")
            raise

    print("\n" + describe_sent_code(sent) + "\n")

    while True:
        code = input("Enter the login code (or type 'resend' or 'qr'): ").strip()
        if not code:
            continue

        if code.lower() == "qr":
            await qr_login_flow(client)
            return

        if code.lower() == "resend":
            try:
                sent = await client(ResendCodeRequest(phone, sent.phone_code_hash))
                print("\n" + describe_sent_code(sent) + "\n")
            except FloodWaitError as exc:
                print(f"⏳ Please wait {exc.seconds}s before resending.")
            except RPCError as exc:
                print(f"⚠️ Could not resend via alternate channel: {exc}")
                print("   Tip: type 'qr' to sign in by scanning a QR code instead.")
            continue

        try:
            await client.sign_in(phone=phone, code=code, phone_code_hash=sent.phone_code_hash)
            return
        except PhoneCodeInvalidError:
            print("❌ Wrong code. Check the 'Telegram' chat inside your app, or type 'qr'.")
        except PhoneCodeExpiredError:
            print("⌛ Code expired. Requesting a fresh code...")
            sent = await client.send_code_request(phone)
            print("\n" + describe_sent_code(sent) + "\n")
        except SessionPasswordNeededError:
            await _complete_2fa_login(client)
            return
