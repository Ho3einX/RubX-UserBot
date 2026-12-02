"""Opt-in live checks against Rubika. Read-only: no message is sent.

Run with a logged-in RubX string session:

    RUBX_USERBOT_LIVE_SESSION="<StringSession>" pytest tests/live -m live
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from userbot.config.settings import Settings
from userbot.core.app import Application
from userbot.core.client import UserbotClient, build_rubx_client
from userbot.core.database import Database

SESSION = os.environ.get("RUBX_USERBOT_LIVE_SESSION")

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(not SESSION, reason="set RUBX_USERBOT_LIVE_SESSION to run live tests"),
]


async def _refuse_prompt(prompt: str) -> str:
    raise RuntimeError("the live session is not logged in; refusing to prompt")


async def test_live_session_reads(tmp_path: Path) -> None:
    settings = Settings(base_dir=tmp_path, session_string=SESSION)
    settings.ensure_dirs()
    client = UserbotClient(build_rubx_client(settings))
    app = Application(settings, client, db=Database(":memory:"))
    try:
        await app.setup()
        await client.start(_refuse_prompt, _refuse_prompt)
        me = await client.call(client.raw.get_me, idempotent=True)
        assert me.find_keys("user_guid") == client.guid
        server_time = await client.call(client.raw.get_time, idempotent=True)
        assert server_time is not None
        chats = await client.call(client.raw.get_chats, idempotent=True)
        assert chats is not None
    finally:
        await app.shutdown()
