"""Run the RubX userbot: ``python main.py``.

The first run asks for the phone number, the login code and, when enabled,
the two-step password on the terminal. Answers are never logged or stored
except as the RubX session the login produces.
"""

from __future__ import annotations

import asyncio
import getpass
import os
import signal
import sys

from userbot.config.settings import load_settings
from userbot.core.app import Application
from userbot.core.client import UserbotClient, build_rubx_client
from userbot.core.logger import setup_logging


async def ask_code(prompt: str) -> str:
    """Read the login code without echoing it."""
    return await asyncio.to_thread(getpass.getpass, prompt)


async def ask_password(prompt: str) -> str:
    """Read the two-step password without echoing it."""
    return await asyncio.to_thread(getpass.getpass, prompt)


async def amain() -> str:
    """Build and run the application; returns the stop reason."""
    settings = load_settings()
    settings.ensure_dirs()
    errors = setup_logging(settings.log_level, settings.log_dir)
    app = Application(settings, UserbotClient(build_rubx_client(settings)), errors=errors)
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, app.request_stop, "shutdown", 0.0)
        except (NotImplementedError, RuntimeError):
            pass
    return await app.run(ask_code, ask_password)


def main() -> None:
    """Entry point; re-executes the process when ``.restart`` was used."""
    try:
        reason = asyncio.run(amain())
    except KeyboardInterrupt:
        reason = "shutdown"
    if reason == "restart":
        os.execv(sys.executable, [sys.executable, *sys.argv])


if __name__ == "__main__":
    main()
