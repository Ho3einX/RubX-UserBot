"""External HTTP helper against a local server, Persian default, and storage permissions."""

from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest
from aiohttp import web

from tests.conftest import FakeRubX, make_settings, make_update
from userbot.core.app import Application
from userbot.core.client import UserbotClient
from userbot.core.database import Database
from userbot.core.http import MAX_BYTES, ExternalHTTP, ServiceDisabled, ServiceError


@pytest.fixture
async def server() -> str:
    async def ok(request: web.Request) -> web.Response:
        return web.json_response({"q": request.query.get("q")})

    async def missing(request: web.Request) -> web.Response:
        return web.Response(status=404)

    async def huge(request: web.Request) -> web.Response:
        return web.Response(body=b"x" * (MAX_BYTES + 10))

    async def broken(request: web.Request) -> web.Response:
        return web.Response(text="not json")

    app = web.Application()
    app.router.add_get("/ok", ok)
    app.router.add_get("/missing", missing)
    app.router.add_get("/huge", huge)
    app.router.add_get("/broken", broken)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    yield f"http://127.0.0.1:{port}"
    await runner.cleanup()


async def test_external_http(server: str) -> None:
    http = ExternalHTTP(timeout=5)
    try:
        assert await http.get_json(f"{server}/ok", {"q": "سلام"}) == {"q": "سلام"}
        with pytest.raises(ServiceError, match="404"):
            await http.get_json(f"{server}/missing")
        with pytest.raises(ServiceError, match="too large"):
            await http.get_bytes(f"{server}/huge")
        with pytest.raises(ServiceError, match="JSON"):
            await http.get_json(f"{server}/broken")
        with pytest.raises(ServiceError):
            await http.get_json("http://127.0.0.1:1/")
        assert http.failures == 4
        http.enabled = False
        with pytest.raises(ServiceDisabled):
            await http.get_json(f"{server}/ok")
    finally:
        await http.close()
        await http.close()


async def test_persian_is_the_default_language(tmp_path: Path) -> None:
    fake = FakeRubX()
    app = Application(make_settings(tmp_path), UserbotClient(fake), db=Database(":memory:"))
    await app.setup()
    try:
        assert app.prefs.get("language") == "fa"
        await app.dispatcher.handle_update(make_update(fake, ".ping"))
        text = fake.called("edit_message")[0][0][2]
        assert "پونگ" in text
    finally:
        await app.shutdown()


@pytest.mark.skipif(os.name != "posix", reason="POSIX permissions")
def test_sessions_directory_is_private(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    mode = stat.S_IMODE(settings.sessions_dir.stat().st_mode)
    assert mode == 0o700
