"""Tests for persistent settings and credential loading."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from userbot.config import SettingsStore, load_credentials


class TestConfig(unittest.TestCase):
    def test_settings_store_creates_and_persists_updates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            store = SettingsStore(path=cfg_path)
            self.assertTrue(cfg_path.exists())
            self.assertEqual(store.get("clock", "style"), "bold")

            store.update("clock", style="mono", format_24h=False)
            reloaded = SettingsStore(path=cfg_path)
            self.assertEqual(reloaded.get("clock", "style"), "mono")
            self.assertFalse(reloaded.get("clock", "format_24h"))
            # Unmodified defaults stay intact
            self.assertEqual(reloaded.get("clock", "place"), "last_name")

    def test_settings_store_merges_missing_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            cfg_path.write_text(json.dumps({"clock": {"enabled": False}}), encoding="utf-8")
            store = SettingsStore(path=cfg_path)
            self.assertFalse(store.get("clock", "enabled"))
            self.assertEqual(store.get("clock", "emoji_mode"), "auto")
            self.assertIn("afk", store.data)

    def test_load_credentials_from_env_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env_path = Path(tmp) / ".env"
            env_path.write_text(
                "API_ID=123456\nAPI_HASH=abcdef1234567890\nSESSION_NAME=test_sess\n"
                "SESSION_STRING=1fake_string_session\nCMD_PREFIX=!\n",
                encoding="utf-8",
            )
            old_env = {
                k: os.environ.pop(k, None)
                for k in ("API_ID", "API_HASH", "SESSION_NAME", "SESSION_STRING", "CMD_PREFIX")
            }
            try:
                creds = load_credentials(env_path=env_path)
                self.assertEqual(creds.api_id, 123456)
                self.assertEqual(creds.api_hash, "abcdef1234567890")
                self.assertEqual(creds.session_name, "test_sess")
                self.assertEqual(creds.session_string, "1fake_string_session")
                self.assertEqual(creds.cmd_prefix, "!")
            finally:
                for k, v in old_env.items():
                    if v is not None:
                        os.environ[k] = v
                    else:
                        os.environ.pop(k, None)

    def test_settings_store_seeds_from_config_json_env(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            payload = json.dumps({"clock": {"style": "filled", "show_ampm": False}})
            old_cfg = os.environ.get("CONFIG_JSON")
            os.environ["CONFIG_JSON"] = payload
            try:
                store = SettingsStore(path=cfg_path, default_tz="Africa/Cairo")
                self.assertEqual(store.get("clock", "style"), "filled")
                self.assertFalse(store.get("clock", "show_ampm"))
                self.assertEqual(store.get("timezone", "mode"), "manual")
                self.assertEqual(store.get("timezone", "manual_tz"), "Africa/Cairo")
            finally:
                if old_cfg is None:
                    os.environ.pop("CONFIG_JSON", None)
                else:
                    os.environ["CONFIG_JSON"] = old_cfg

    def test_load_credentials_missing_raises(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env_path = Path(tmp) / "missing.env"
            old_id = os.environ.pop("API_ID", None)
            old_hash = os.environ.pop("API_HASH", None)
            try:
                with self.assertRaises(ValueError):
                    load_credentials(env_path=env_path)
            finally:
                if old_id is not None:
                    os.environ["API_ID"] = old_id
                if old_hash is not None:
                    os.environ["API_HASH"] = old_hash


if __name__ == "__main__":
    unittest.main()
