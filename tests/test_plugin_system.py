"""System plugin commands."""

from __future__ import annotations

import pytest
from rubx.types import Update

from tests.conftest import GROUP, OTHER, Harness


async def test_builtin_plugins_load(harness: Harness) -> None:
    loaded = {name for name, info in harness.app.plugins.plugins.items() if info.loaded}
    assert {"system", "account", "messaging"} <= loaded


async def test_help_overview_category_command_and_search(harness: Harness) -> None:
    await harness.send(".help")
    assert "Help" in harness.last() and "system" in harness.last()
    await harness.send(".help system", message_id="501")
    assert ".ping" in harness.last()
    await harness.send(".help ping", message_id="502")
    assert "Usage" in harness.last() and "owner" in harness.last()
    await harness.send(".help Round", message_id="503")
    assert ".ping" in harness.last()
    await harness.send(".help pnig", message_id="504")
    assert ".ping" in harness.last()
    await harness.send(".commands", message_id="505")
    assert "ping" in harness.last()


async def test_help_in_persian(harness: Harness) -> None:
    await harness.app.prefs.set("language", "fa")
    await harness.send(".راهنما")
    assert "راهنما" in harness.last()


async def test_ping_uptime_version_info(harness: Harness) -> None:
    for index, name in enumerate(("ping", "uptime", "version", "info", "stats", "status", "perf", "health")):
        await harness.send(f".{name}", message_id=str(600 + index))
    out = harness.texts()
    assert "Pong" in out[0]
    assert "Uptime" in out[1]
    assert "RubX" in out[2]
    assert "About" in out[3]
    assert "Statistics" in out[4]
    assert "Status" in out[5]
    assert "Performance" in out[6]
    assert "Health" in out[7]
    assert harness.fake.called("get_time")


async def test_enable_disable_command_and_plugin(harness: Harness) -> None:
    await harness.send(".disable ping --command")
    assert "disabled" in harness.last()
    await harness.send(".ping", message_id="501")
    assert "is disabled" in harness.last()
    await harness.send(".enable ping", message_id="502")
    await harness.send(".disable help", message_id="503")
    assert "cannot be disabled" in harness.last()
    await harness.send(".disable account", message_id="504")
    assert harness.app.registry.resolve("me") is None
    await harness.send(".enable account", message_id="505")
    assert harness.app.registry.resolve("me") is not None
    await harness.send(".disable system", message_id="506")
    assert "cannot be disabled" in harness.last()


async def test_reload_and_plugin_listing(harness: Harness) -> None:
    await harness.send(".reload messaging")
    assert "✅ messaging" in harness.last()
    assert harness.app.registry.resolve("say") is not None
    await harness.send(".reload system", message_id="501")
    assert "cannot be reloaded" in harness.last()
    await harness.send(".plugins", message_id="502")
    assert "✅ **system**" in harness.last()
    await harness.send(".plugininfo account", message_id="503")
    assert "contacts" in harness.last()


async def test_config_prefix_language_theme(harness: Harness) -> None:
    await harness.send(".config")
    assert "command_timeout" in harness.last()
    await harness.send(".config command_timeout 30", message_id="501")
    assert harness.app.prefs.get("command_timeout") == 30
    await harness.send(".config command_timeout 1", message_id="502")
    assert "Invalid" in harness.last()
    await harness.send(".config nope 1", message_id="503")
    assert "no setting" in harness.last()
    await harness.send(".setprefix ! .", message_id="504")
    assert harness.app.prefixes == ["!", "."]
    await harness.send("!prefix", message_id="505")
    assert "`!`" in harness.last()
    await harness.send(".theme minimal", message_id="506")
    assert harness.app.prefs.get("theme") == "minimal"
    await harness.send(".language fa", message_id="507")
    assert "فارسی" in harness.last()
    await harness.send(".config reset language", message_id="508")
    assert harness.app.prefs.get("language") == "fa"


async def test_confirm_flow_and_scoping(harness: Harness) -> None:
    await harness.app.repos.notes.save("a", "x")
    await harness.send(".clear")
    assert "Confirmation" in harness.last()
    assert await harness.app.repos.notes.get("a") is not None
    await harness.send(".confirm", chat=GROUP, message_id="501")
    assert "Nothing" in harness.last()
    await harness.send(".confirm", message_id="502")
    assert await harness.app.repos.notes.get("a") is None
    await harness.send(".confirm", message_id="503")
    assert "Nothing" in harness.last()
    await harness.app.repos.notes.save("b", "y")
    await harness.send(".clear", message_id="504")
    await harness.send(".abort", message_id="505")
    assert "Cancelled" in harness.last()
    assert await harness.app.repos.notes.get("b") is not None


async def test_sudo_management(harness: Harness) -> None:
    await harness.send(f".sudo add {OTHER}")
    assert OTHER in harness.app.permissions.sudo
    await harness.send(".sudo list", message_id="501")
    assert OTHER in harness.last()
    await harness.send(".ping", author=OTHER, chat=GROUP, message_id="502")
    assert len(harness.fake.called("get_time")) == 0
    await harness.send(".id", author=OTHER, chat=GROUP, message_id="503")
    assert GROUP in harness.last()
    await harness.send(f".sudo del {OTHER}", message_id="504")
    assert OTHER not in harness.app.permissions.sudo


async def test_tasks_cancel_errors_logs_cache_debug(harness: Harness) -> None:
    await harness.send(".tasks")
    assert "Tasks" in harness.last()
    await harness.send(".cancel 999", message_id="501")
    assert "Not found" in harness.last()
    await harness.send(".errors", message_id="502")
    assert "No errors" in harness.last()
    await harness.send(".logs", message_id="503")
    assert "No logs" in harness.last()
    await harness.send(".cache", message_id="504")
    assert "hit_ratio" in harness.last()
    await harness.send(".debug on", message_id="505")
    assert "on" in harness.last()
    await harness.send(".debug off", message_id="506")


async def test_backup_restore_export_cleanup(harness: Harness) -> None:
    app = harness.app
    await harness.send(".backup")
    assert "Backup created" in harness.last()
    await harness.send(".restore", message_id="501")
    name = harness.last().split("`")[1]
    await app.repos.notes.save("after", "x")
    await harness.send(f".restore {name}", message_id="502")
    await harness.send(".confirm", message_id="503")
    assert "restored" in harness.last()
    assert await app.repos.notes.get("after") is None
    await harness.send(".export --send", message_id="504")
    assert "Export created" in harness.last()
    assert harness.fake.called("send_document")[0][0][0] == "me"
    await harness.send(".cleanup 0", message_id="505")
    await harness.send(".confirm", message_id="506")
    assert "Removed" in harness.last()


async def test_import_from_replied_file(harness: Harness) -> None:
    import json

    payload = json.dumps(
        {
            "format": "rubx-userbot-export",
            "version": 1,
            "tables": {"notes": [{"name": "imp", "content": "ok", "created_at": 0, "updated_at": 0}]},
        }
    ).encode()
    harness.fake.on(
        "get_messages_by_id",
        {
            "messages": [
                {"message_id": "9", "file_inline": {"type": "File", "file_name": "e.json", "size": len(payload)}}
            ]
        },
    )
    harness.fake.on("download", lambda *a, **k: payload)
    await harness.send(".import", reply_to="9")
    assert "Confirmation" in harness.last()
    await harness.send(".confirm", message_id="501")
    assert "Imported 1 rows" in harness.last()
    assert (await harness.app.repos.notes.get("imp")) is not None


async def test_install_requires_confirmation(harness: Harness) -> None:
    source = (
        b'PLUGIN_NAME = "extra"\nPLUGIN_VERSION = "0.1.0"\n'
        b"from userbot.core.command import command\n"
        b'@command("extra")\nasync def extra(ctx):\n    await ctx.respond("extra works")\n'
    )
    harness.fake.on(
        "get_messages_by_id",
        {"messages": [{"message_id": "9", "file_inline": {"type": "File", "file_name": "extra.py", "size": 10}}]},
    )
    harness.fake.on("download", lambda *a, **k: source)
    await harness.send(".install", reply_to="9")
    assert "SHA-256" in harness.last() and harness.app.registry.resolve("extra") is None
    await harness.send(".confirm", message_id="501")
    assert "installed" in harness.last()
    await harness.send(".extra", message_id="502")
    assert harness.last() == "extra works"
    await harness.send(".uninstall extra", message_id="503")
    await harness.send(".confirm", message_id="504")
    assert harness.app.registry.resolve("extra") is None


async def test_restart_and_shutdown_request_stop(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    reasons: list[str] = []
    monkeypatch.setattr(harness.app, "request_stop", lambda reason="shutdown", delay=1.0: reasons.append(reason))
    await harness.send(".restart")
    await harness.send(".shutdown", message_id="501")
    assert reasons == ["restart", "shutdown"]
    assert await harness.app.repos.state.get("restart_chat") is not None


def test_update_type_is_real() -> None:
    assert Update({"a": 1}).a == 1
