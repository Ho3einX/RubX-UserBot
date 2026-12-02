"""Client wrapper retries and echo detection; application lifecycle and shutdown."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from rubx import exceptions

from tests.conftest import FakeRubX, make_settings
from userbot.core.app import Application
from userbot.core.client import UserbotClient, build_rubx_client
from userbot.core.database import Database
from userbot.core.logger import secrets


async def test_retries_rate_limits_but_not_unsafe_network_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeRubX()
    client = UserbotClient(fake)
    monkeypatch.setattr(asyncio, "sleep", _instant)
    attempts = {"n": 0}

    def flaky(*args: object, **kwargs: object) -> object:
        attempts["n"] += 1
        if attempts["n"] < 3:
            return exceptions.TooRequests({"status_det": "TOO_REQUESTS"})
        return {"status": "OK"}

    fake.on("get_me", flaky)
    await client.call(fake.get_me)
    assert attempts["n"] == 3 and client.retries == 2
    fake.on("send_message", exceptions.NetworkError("down"))
    with pytest.raises(exceptions.NetworkError):
        await client.call(fake.send_message, "u0x", "hi")
    assert len(fake.called("send_message")) == 1
    fake.on("get_chats", exceptions.NetworkError("down"))
    with pytest.raises(exceptions.NetworkError):
        await client.call(fake.get_chats, idempotent=True, attempts=2)
    assert len(fake.called("get_chats")) == 2


async def _instant(delay: float) -> None:
    return None


async def test_echo_detection_uses_plain_text() -> None:
    fake = FakeRubX()
    client = UserbotClient(fake)
    result = await client.send_text("u0chat", "**.ping** result")
    assert client.is_own_echo("u0chat", "x", ".ping result")
    assert not client.is_own_echo("u0chat", "x", ".ping result")
    assert client.is_own_echo("u0chat", result.message_id, None)
    assert not client.is_own_echo("u0other", result.message_id, None)


async def test_start_registers_secrets() -> None:
    fake = FakeRubX()
    client = UserbotClient(fake)
    await client.start()
    assert secrets.redact(f"x {fake.auth} y") == "x *** y"
    assert client.guid == fake.guid


def test_build_rubx_client_uses_string_session(tmp_path: Path) -> None:
    from rubx import StringSession

    settings = make_settings(tmp_path)
    raw = build_rubx_client(settings)
    assert raw.parse_mode == "markdown"
    settings_with_string = make_settings(tmp_path, session_string=StringSession().save() or "")
    assert build_rubx_client(settings_with_string) is not None


async def test_run_and_request_stop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeRubX()
    settings = make_settings(tmp_path)
    app = Application(settings, UserbotClient(fake), db=Database(":memory:"))
    monkeypatch.setattr(app.plugins, "discover_builtin", lambda: [])
    monkeypatch.setattr("userbot.core.app.print_banner", lambda *a, **k: None)
    monkeypatch.setattr("userbot.core.app.print_status", lambda *a, **k: None)

    async def stop_soon() -> None:
        await asyncio.sleep(0.05)
        app.request_stop("restart", delay=0)

    stopper = asyncio.create_task(stop_soon())
    reason = await asyncio.wait_for(app.run(), 5)
    await stopper
    assert reason == "restart"
    assert fake.started and fake.stopped and len(fake.handlers) == 1
    assert not app.db.is_open
    await app.shutdown()
