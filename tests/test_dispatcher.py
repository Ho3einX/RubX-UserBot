"""Dispatcher: prefixes, aliases, permissions, checks, cooldowns, errors and message handlers."""

from __future__ import annotations

import asyncio
from typing import Any

from rubx import exceptions

from tests.conftest import GROUP, OTHER, OWNER, FakeRubX, make_update
from userbot.config.permissions import Level
from userbot.core.app import Application
from userbot.core.command import COMMAND_ATTR, EVENT_ATTR, command, on_message
from userbot.core.context import Context, MessageEvent, StopPropagation, UserError


def register(app: Application, func: Any, plugin: str = "test") -> None:
    spec = getattr(func, COMMAND_ATTR)
    spec.plugin = plugin
    spec.category = plugin
    app.registry.add(spec)


def texts(fake: FakeRubX) -> list[str]:
    out = []
    for name, args, _kwargs in fake.calls:
        if name in ("send_message", "edit_message"):
            out.append(args[1] if name == "send_message" else args[2])
    return out


async def feed(app: Application, fake: FakeRubX, text: str, **kwargs: Any) -> None:
    await app.dispatcher.handle_update(make_update(fake, text, **kwargs))


async def test_owner_command_edits_trigger(bare_app: Application, fake: FakeRubX) -> None:
    @command("ping", aliases=["p"])
    async def ping(ctx: Context) -> None:
        await ctx.respond("Pong!")

    register(bare_app, ping)
    await feed(bare_app, fake, ".p")
    assert fake.names() == ["edit_message"]
    assert fake.called("edit_message")[0][0][:3] == (OTHER, "500", "Pong!")


async def test_prefix_change_and_reply_mode(bare_app: Application, fake: FakeRubX) -> None:
    @command("ping")
    async def ping(ctx: Context) -> None:
        await ctx.respond("Pong!")

    register(bare_app, ping)
    await bare_app.prefs.set("prefixes", "!")
    await bare_app.prefs.set("edit_responses", False)
    await feed(bare_app, fake, ".ping")
    assert fake.calls == []
    await feed(bare_app, fake, "!ping")
    assert fake.names() == ["send_message"]
    assert fake.called("send_message")[0][1]["reply_to_message_id"] == "500"


async def test_permissions_and_sudo(bare_app: Application, fake: FakeRubX) -> None:
    @command("secret")
    async def secret(ctx: Context) -> None:
        await ctx.respond("owner only")

    @command("open", permission=Level.SUDO)
    async def opened(ctx: Context) -> None:
        await ctx.respond(f"level {int(ctx.level)}")

    register(bare_app, secret)
    register(bare_app, opened)
    await feed(bare_app, fake, ".secret", author=OTHER, chat=GROUP)
    await feed(bare_app, fake, ".open", author=OTHER, chat=GROUP)
    assert fake.calls == []
    await bare_app.repos.sudo.add(OTHER, int(Level.OWNER))
    await bare_app.permissions.load(bare_app.repos.sudo)
    await feed(bare_app, fake, ".secret", author=OTHER, chat=GROUP)
    await feed(bare_app, fake, ".open", author=OTHER, chat=GROUP)
    assert texts(fake) == ["level 1"]
    assert fake.names() == ["send_message"]


async def test_overrides_disable_and_permission(bare_app: Application, fake: FakeRubX) -> None:
    @command("pub", permission=Level.PUBLIC)
    async def pub(ctx: Context) -> None:
        await ctx.respond("hi")

    register(bare_app, pub)
    await bare_app.prefs.set("public_cooldown", 0)
    await feed(bare_app, fake, ".pub", author=OTHER, chat=GROUP)
    assert texts(fake) == ["hi"]
    await bare_app.repos.commands.set_override("pub", permission=int(Level.OWNER))
    await bare_app.reload_overrides()
    await feed(bare_app, fake, ".pub", author=OTHER, chat=GROUP, message_id="501")
    assert len(texts(fake)) == 1
    await bare_app.repos.commands.set_override("pub", enabled=False)
    await bare_app.reload_overrides()
    await feed(bare_app, fake, ".pub")
    assert "disabled" in texts(fake)[-1]


async def test_checks_chat_type_reply_args(bare_app: Application, fake: FakeRubX) -> None:
    @command("g", chat_types=["group"], requires_reply=True, min_args=1, usage="<x>")
    async def group_only(ctx: Context) -> None:
        await ctx.respond("ran")

    register(bare_app, group_only)
    await feed(bare_app, fake, ".g a")
    assert "only works" in texts(fake)[-1]
    await feed(bare_app, fake, ".g a", chat=GROUP, message_id="501")
    assert "Reply" in texts(fake)[-1]
    await feed(bare_app, fake, ".g", chat=GROUP, reply_to="1", message_id="502")
    assert "Usage" in texts(fake)[-1]
    await feed(bare_app, fake, ".g a", chat=GROUP, reply_to="1", message_id="503")
    assert texts(fake)[-1] == "ran"


async def test_cooldown(bare_app: Application, fake: FakeRubX) -> None:
    @command("slow", cooldown=60, permission=Level.SUDO)
    async def slow(ctx: Context) -> None:
        await ctx.respond("ok")

    register(bare_app, slow)
    await bare_app.repos.sudo.add(OTHER, int(Level.SUDO))
    await bare_app.permissions.load(bare_app.repos.sudo)
    await feed(bare_app, fake, ".slow", author=OTHER, chat=GROUP)
    await feed(bare_app, fake, ".slow", author=OTHER, chat=GROUP, message_id="501")
    assert texts(fake)[0] == "ok" and "wait" in texts(fake)[1]
    await feed(bare_app, fake, ".slow", message_id="502")
    await feed(bare_app, fake, ".slow", message_id="503")
    assert texts(fake)[2:] == ["ok", "ok"]


async def test_errors_are_contained(bare_app: Application, fake: FakeRubX) -> None:
    @command("crash")
    async def crash(ctx: Context) -> None:
        raise RuntimeError("bug")

    @command("rate")
    async def rate(ctx: Context) -> None:
        raise exceptions.TooRequests({"status": "ERROR_ACTION", "status_det": "TOO_REQUESTS"})

    @command("api")
    async def api(ctx: Context) -> None:
        raise exceptions.RequestError({"status": "ERROR_ACTION", "status_det": "NOT_ALLOWED"})

    @command("usr")
    async def usr(ctx: Context) -> None:
        raise UserError("error.not_found")

    @command("net")
    async def net(ctx: Context) -> None:
        raise exceptions.NetworkError("down")

    @command("num")
    async def num(ctx: Context) -> None:
        ctx.args.int(0)

    for func in (crash, rate, api, usr, net, num):
        register(bare_app, func)
    for name in ("crash", "rate", "api", "usr", "net", "num"):
        await feed(bare_app, fake, f".{name}")
    out = texts(fake)
    assert "Internal error" in out[0]
    assert "rate limiting" in out[1]
    assert "NOT_ALLOWED" in out[2]
    assert out[3] == "🔍 Not found."
    assert "Network" in out[4]
    assert "Usage" in out[5]
    assert bare_app.dispatcher.command_metrics["crash"].errors == 1
    stats = {row["name"]: row for row in await bare_app.repos.commands.stats()}
    assert stats["crash"]["errors"] == 1 and stats["usr"]["errors"] == 0


async def test_timeout(bare_app: Application, fake: FakeRubX) -> None:
    @command("hang")
    async def hang(ctx: Context) -> None:
        await asyncio.sleep(10)

    register(bare_app, hang)
    await bare_app.prefs.set("command_timeout", 5)
    bare_app.prefs._values["command_timeout"] = 0.05
    await feed(bare_app, fake, ".hang")
    assert "timed out" in texts(fake)[-1]


async def test_unknown_command_suggests_for_owner_only(bare_app: Application, fake: FakeRubX) -> None:
    @command("ping")
    async def ping(ctx: Context) -> None:
        await ctx.respond("x")

    register(bare_app, ping)
    await feed(bare_app, fake, ".pnig")
    assert ".ping" in texts(fake)[-1]
    before = len(fake.calls)
    await feed(bare_app, fake, ".pnig", author=OTHER, chat=GROUP)
    await feed(bare_app, fake, ".zzzzzz")
    assert len(fake.calls) == before


async def test_edits_and_own_echoes_are_ignored(bare_app: Application, fake: FakeRubX) -> None:
    calls: list[str] = []

    @command("ping")
    async def ping(ctx: Context) -> None:
        calls.append("x")
        await ctx.client.send_text(ctx.chat_guid, ".ping")

    register(bare_app, ping)
    await feed(bare_app, fake, ".ping", action="Edit")
    assert calls == []
    await feed(bare_app, fake, ".ping")
    await feed(bare_app, fake, ".ping", message_id="777")
    assert calls == ["x"]


async def test_message_handlers_priority_and_stop(bare_app: Application, fake: FakeRubX) -> None:
    seen: list[str] = []

    @on_message(priority=10)
    async def first(event: MessageEvent) -> None:
        seen.append("first:" + event.text)
        if event.text == "stop":
            raise StopPropagation

    @on_message(priority=20, chat_types=["group"])
    async def second(event: MessageEvent) -> None:
        seen.append("second:" + event.text)

    @on_message(priority=30, include_own=True)
    async def broken(event: MessageEvent) -> None:
        raise RuntimeError("handler bug")

    specs = [getattr(func, EVENT_ATTR) for func in (second, first, broken)]
    for spec in specs:
        spec.plugin = "test"
    bare_app.events.subscribe("test", specs)
    await feed(bare_app, fake, "hello", author=OTHER, chat=GROUP)
    await feed(bare_app, fake, "stop", author=OTHER, chat=GROUP)
    await feed(bare_app, fake, "mine", author=OWNER, chat=GROUP)
    await feed(bare_app, fake, "dm", author=OTHER)
    assert seen == ["first:hello", "second:hello", "first:stop", "first:dm"]
    assert bare_app.dispatcher.event_metrics["test.broken"].errors == 3


async def test_non_message_updates_are_ignored(bare_app: Application, fake: FakeRubX) -> None:
    from rubx.types import Update

    await bare_app.dispatcher.handle_update(Update({"object_guid": GROUP, "chat": {}}, fake))
    assert bare_app.dispatcher.updates == 0
