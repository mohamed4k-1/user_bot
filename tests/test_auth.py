"""Unit tests for login code delivery descriptions and QR login flow."""

from __future__ import annotations

import asyncio
import ipaddress
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from telethon.crypto import AuthKey
from telethon.errors import SessionPasswordNeededError
from telethon.sessions import SQLiteSession, StringSession
from telethon.tl import types

from export_session import export_sqlite_session_to_string
from userbot.auth import (
    build_telegram_client,
    describe_sent_code,
    interactive_login,
    qr_login_flow,
    render_qr_ascii,
)


class _FakeQRLogin:
    def __init__(self, outcomes: list[object]) -> None:
        self._outcomes = list(outcomes)
        self.url = "tg://login?token=fake_token_123"
        self.recreated = 0

    async def wait(self, timeout: float | None = None):
        outcome = self._outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    async def recreate(self) -> None:
        self.recreated += 1
        self.url = f"tg://login?token=refreshed_{self.recreated}"


class _FakeQRClient:
    def __init__(self, qr_obj: _FakeQRLogin) -> None:
        self._qr = qr_obj
        self.passwords: list[str] = []

    async def qr_login(self):
        return self._qr

    async def sign_in(self, password: str):
        self.passwords.append(password)
        return True


class TestAuthHelpers(unittest.IsolatedAsyncioTestCase):
    def test_describe_sent_code_app_and_sms(self) -> None:
        app_sent = SimpleNamespace(
            type=types.auth.SentCodeTypeApp(length=5),
            next_type=types.auth.SentCodeTypeSms(length=5),
            timeout=60,
        )
        text_app = describe_sent_code(app_sent)
        self.assertIn("IN-APP MESSAGE", text_app)
        self.assertIn("Telegram", text_app)
        self.assertIn("resend", text_app)

        sms_sent = SimpleNamespace(
            type=types.auth.SentCodeTypeSms(length=5),
            next_type=None,
            timeout=None,
        )
        text_sms = describe_sent_code(sms_sent)
        self.assertIn("SMS", text_sms)

    def test_render_qr_ascii_non_empty(self) -> None:
        rendered = render_qr_ascii("tg://login?token=abc123")
        self.assertTrue(len(rendered.splitlines()) > 10)
        self.assertTrue(any(ch in rendered for ch in ("█", "▀", "▄")))

    async def test_qr_login_recreates_on_timeout_and_handles_2fa(self) -> None:
        fake_qr = _FakeQRLogin(
            [
                asyncio.TimeoutError(),
                SessionPasswordNeededError(request=None),
            ]
        )
        client = _FakeQRClient(fake_qr)
        with patch("userbot.auth.getpass.getpass", return_value="secret2fa"), patch(
            "builtins.print"
        ):
            await qr_login_flow(client, refresh_seconds=1.0)
        self.assertEqual(fake_qr.recreated, 1)
        self.assertEqual(client.passwords, ["secret2fa"])

    async def test_headless_interactive_login_raises_runtime_error(self) -> None:
        class _UnauthClient:
            def is_connected(self) -> bool:
                return True

            async def is_user_authorized(self) -> bool:
                return False

        with patch("userbot.auth.sys.stdin.isatty", return_value=False):
            with self.assertRaises(RuntimeError):
                await interactive_login(_UnauthClient())

    def test_export_sqlite_session_and_build_string_client(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sess_path = Path(tmp) / "test.session"
            sqlite_sess = SQLiteSession(str(sess_path))
            sqlite_sess.set_dc(2, "149.154.167.50", 443)
            sqlite_sess.auth_key = AuthKey(data=b"A" * 256)
            sqlite_sess.save()
            sqlite_sess.close()

            exported = export_sqlite_session_to_string(Path(tmp) / "test")
            parsed = StringSession(exported)
            self.assertEqual(parsed.dc_id, 2)
            self.assertEqual(ipaddress.ip_address(parsed.server_address).exploded, "149.154.167.50")

            client = build_telegram_client(sess_path, 12345, "hash", session_string=exported)
            self.assertIsInstance(client.session, StringSession)
            client.session.close()


if __name__ == "__main__":
    unittest.main()
