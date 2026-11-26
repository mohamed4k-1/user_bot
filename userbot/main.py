"""Main entrypoint for running the Telegram account manager userbot."""

from __future__ import annotations

import asyncio
import logging
import signal
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .auth import build_telegram_client, interactive_login
from .config import BASE_DIR, SettingsStore, load_credentials
from .plugins import AppContext, register_all_plugins
from .profile_manager import ProfileManager
from .timezone_utils import TimezoneDetector


def configure_logging(log_path: Path | None = None) -> None:
    """Configure console and rotating file logging."""
    target = log_path or (BASE_DIR / "userbot.log")
    fmt = "%(asctime)s | %(levelname)-7s | %(name)s | %(message)s"
    handlers: list[logging.Handler] = [
        logging.StreamHandler(sys.stdout),
        RotatingFileHandler(target, maxBytes=1_000_000, backupCount=2, encoding="utf-8"),
    ]
    logging.basicConfig(level=logging.INFO, format=fmt, handlers=handlers)
    logging.getLogger("telethon").setLevel(logging.WARNING)


async def run_bot() -> int:
    """Initialize credentials, Telegram client, plugins, and background tasks."""
    configure_logging()
    logger = logging.getLogger("userbot.main")

    try:
        creds = load_credentials()
    except ValueError as exc:
        print(f"\n[Setup Required] {exc}")
        print("Run `./run.sh --setup` (or `.venv/bin/python setup_wizard.py`) first.\n")
        return 1

    store = SettingsStore(default_tz=creds.default_timezone)
    tz_detector = TimezoneDetector()

    client = build_telegram_client(
        creds.session_path,
        creds.api_id,
        creds.api_hash,
        session_string=creds.session_string,
    )
    profile_manager = ProfileManager(client=client, store=store, tz_detector=tz_detector)
    ctx = AppContext(
        client=client,
        store=store,
        tz_detector=tz_detector,
        profile_manager=profile_manager,
        cmd_prefix=creds.cmd_prefix,
    )
    register_all_plugins(ctx)

    logger.info("Connecting to Telegram...")
    try:
        await interactive_login(client)
    except RuntimeError as exc:
        logger.error("%s", exc)
        if client.is_connected():
            await client.disconnect()
        return 1
    me = await client.get_me()
    logger.info(
        "Signed in as %s (@%s, id=%s)",
        me.first_name,
        me.username or "no_username",
        me.id,
    )

    # Capture original name/bio once on very first run before any clock edits
    await profile_manager.capture_original_profile()
    profile_manager.start()

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except NotImplementedError:
            pass

    disconnect_task = asyncio.create_task(client.run_until_disconnected(), name="tg-disconnect")
    stop_task = asyncio.create_task(stop_event.wait(), name="tg-stop-wait")

    done, pending = await asyncio.wait(
        {disconnect_task, stop_task},
        return_when=asyncio.FIRST_COMPLETED,
    )
    for task in pending:
        task.cancel()

    logger.info("Shutting down cleanly...")
    await profile_manager.stop()
    if client.is_connected():
        await client.disconnect()
    for task in done:
        exc = task.exception()
        if exc and not isinstance(exc, asyncio.CancelledError):
            logger.error("Client task exited with error: %s", exc)
    return 0


def main() -> None:
    """Synchronous CLI entrypoint."""
    try:
        exit_code = asyncio.run(run_bot())
    except KeyboardInterrupt:
        exit_code = 0
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
