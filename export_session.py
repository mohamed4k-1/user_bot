#!/usr/bin/env python3
"""Export local SQLite session + settings as environment variables for Railway/cloud hosting."""

from __future__ import annotations

import json
from pathlib import Path

from telethon.sessions import SQLiteSession, StringSession

from userbot.config import DEFAULT_CONFIG_PATH, load_credentials
from userbot.timezone_utils import TimezoneDetector


def export_sqlite_session_to_string(session_path: Path) -> str:
    """Convert an authorized Telethon SQLite `.session` file to a StringSession string."""
    db_file = session_path if session_path.suffix == ".session" else Path(f"{session_path}.session")
    if not db_file.exists():
        raise FileNotFoundError(f"Session file not found: {db_file}")
    sqlite_sess = SQLiteSession(str(db_file))
    try:
        token = StringSession.save(sqlite_sess)
    finally:
        sqlite_sess.close()
    if not token:
        raise ValueError("Session file has no saved auth key. Sign in first with `./run.sh`.")
    return token


def main() -> None:
    """Print Railway-ready environment variables for copying into the dashboard."""
    creds = load_credentials()
    session_str = creds.session_string or export_sqlite_session_to_string(creds.session_path)

    detector = TimezoneDetector()
    detected_tz = detector.detect(mode="auto")
    export_tz = creds.default_timezone or detected_tz.name

    cfg_payload = ""
    if DEFAULT_CONFIG_PATH.exists():
        parsed = json.loads(DEFAULT_CONFIG_PATH.read_text(encoding="utf-8"))
        # On a remote server, pin manual timezone to current region if still set to Android auto
        tz_sec = parsed.setdefault("timezone", {})
        if tz_sec.get("mode") == "auto" and not tz_sec.get("manual_tz"):
            tz_sec["mode"] = "manual"
            tz_sec["manual_tz"] = export_tz
        elif tz_sec.get("manual_tz"):
            export_tz = tz_sec["manual_tz"]
        cfg_payload = json.dumps(parsed, separators=(",", ":"), ensure_ascii=False)

    print("\n=== Copy these into Railway -> Service -> Variables ===\n")
    print(f"API_ID={creds.api_id}")
    print(f"API_HASH={creds.api_hash}")
    print(f"SESSION_STRING={session_str}")
    print(f"CMD_PREFIX={creds.cmd_prefix}")
    print(f"DEFAULT_TIMEZONE={export_tz}")
    if cfg_payload:
        print(f"CONFIG_JSON={cfg_payload}")
    print("\nKeep SESSION_STRING and API_HASH private — never commit them to GitHub.\n")


if __name__ == "__main__":
    main()
