"""Automatic moderation engine and its commands."""

from __future__ import annotations

import pytest

from tests.conftest import GROUP, OTHER, THIRD, Harness
from tests.test_plugin_groups import ADMIN, make_admin
from userbot.database.models import GroupSettings
from userbot.plugins.moderation import engine


@pytest.fixture(autouse=True)
def clean_engine_state() -> None:
    engine.reset_state()


async def enable(harness: Harness, **options: object) -> None:
    make_admin(harness.fake)
    settings = GroupSettings(mod_enabled=True)
    for key, value in options.items():
        setattr(settings, key, value)
    await harness.app.repos.groups.save_settings(GROUP, settings)
    harness.app.cache.invalidate()


def deleted(harness: Harness) -> list[list[str]]:
    return [args[1] for args, _ in harness.fake.called("delete_messages")]


async def test_disabled_by_default(harness: Harness) -> None:
    make_admin(harness.fake)
    await harness.send("https://spam.example", chat=GROUP, author=OTHER)
    assert deleted(harness) == []


async def test_antilink_with_rules_and_admin_bypass(harness: Harness) -> None:
    await enable(harness, antilink=True)
    await harness.app.repos.groups.add_link_rule(GROUP, "rubika.ir", "allow")
    await harness.send("visit https://spam.example now", chat=GROUP, author=OTHER, message_id="1")
    await harness.send("see rubika.ir/joing/X", chat=GROUP, author=OTHER, message_id="2")
    await harness.send("https://admins.can", chat=GROUP, author=ADMIN, message_id="3")
    assert deleted(harness) == [["1"]]
    logs = await harness.app.repos.groups.logs(GROUP)
    assert logs[0].actor == "automod" and logs[0].reason.startswith("link:")


async def test_block_rule_applies_without_antilink(harness: Harness) -> None:
    await enable(harness)
    await harness.app.repos.groups.add_link_rule(GROUP, "bad.com", "block")
    await harness.send("go to bad.com", chat=GROUP, author=OTHER, message_id="1")
    await harness.send("go to good.com", chat=GROUP, author=OTHER, message_id="2")
    assert deleted(harness) == [["1"]]


async def test_words_locks_forward_and_bots(harness: Harness) -> None:
    await enable(harness, word_filter=True, locks=["sticker", "photo"], antiforward=True, antibot=True)
    await harness.app.repos.groups.add_word(GROUP, "badword")
    await harness.send("this has BADWORD inside", chat=GROUP, author=OTHER, message_id="1")
    await harness.send(None, chat=GROUP, author=OTHER, message_id="2", extra={"sticker": {"sticker_id": "s"}})
    await harness.send("caption", chat=GROUP, author=OTHER, message_id="3", extra={"file_inline": {"type": "Image"}})
    await harness.send("fwd", chat=GROUP, author=OTHER, message_id="4", extra={"forwarded_from": {"type_from": "User"}})
    await harness.send("beep", chat=GROUP, author="b0bot000000000000000000000000", message_id="5")
    await harness.send("fine text", chat=GROUP, author=OTHER, message_id="6")
    await harness.send("a video", chat=GROUP, author=OTHER, message_id="7", extra={"file_inline": {"type": "Video"}})
    assert deleted(harness) == [["1"], ["2"], ["3"], ["4"], ["5"]]


async def test_flood_mutes_and_muted_messages_are_deleted(harness: Harness) -> None:
    await enable(harness, antiflood=True, flood_limit=3, flood_window=60, flood_action="mute")
    for index in range(4):
        await harness.send(f"msg {index}", chat=GROUP, author=OTHER, message_id=str(index))
    assert deleted(harness) == [["3"]]
    assert await harness.app.repos.groups.in_list(GROUP, OTHER, "muted")
    await harness.send("still talking", chat=GROUP, author=OTHER, message_id="10")
    assert deleted(harness)[-1] == ["10"]


async def test_flood_warn_action(harness: Harness) -> None:
    await enable(harness, antiflood=True, flood_limit=2, flood_window=60, flood_action="warn")
    for index in range(3):
        await harness.send(f"m{index}", chat=GROUP, author=OTHER, message_id=str(index))
    assert await harness.app.repos.groups.warning_count(GROUP, OTHER) == 1


async def test_repeats(harness: Harness) -> None:
    await enable(harness, antispam=True, repeat_limit=3)
    for index in range(3):
        await harness.send("Buy now!", chat=GROUP, author=OTHER, message_id=str(index))
    await harness.send("buy now!", chat=GROUP, author=THIRD, message_id="9")
    assert deleted(harness) == [["2"]]


async def test_blacklist_bans_and_whitelist_bypasses(harness: Harness) -> None:
    await enable(harness, antilink=True)
    await harness.app.repos.groups.list_add(GROUP, OTHER, "blacklist")
    await harness.app.repos.groups.list_add(GROUP, THIRD, "whitelist")
    await harness.send("hello", chat=GROUP, author=OTHER, message_id="1")
    await harness.send("https://x.example", chat=GROUP, author=THIRD, message_id="2")
    assert deleted(harness) == [["1"]]
    assert harness.fake.called("ban_group_member")[0][0] == (GROUP, OTHER)


async def test_violations_stop_later_handlers(harness: Harness) -> None:
    await enable(harness, antilink=True, filters_enabled=True)
    await harness.app.repos.rules.add("filter", "chat", GROUP, "hi", "word", "hello!", cooldown=10)
    await harness.send("hi https://x.example", chat=GROUP, author=OTHER, message_id="1")
    assert "hello!" not in harness.texts()
    await harness.send("hi there", chat=GROUP, author=OTHER, message_id="2")
    assert "hello!" in harness.texts()


async def test_delete_failures_are_contained(harness: Harness) -> None:
    from rubx import exceptions

    await enable(harness, antilink=True)
    harness.fake.on(
        "delete_messages", exceptions.ErrorAction({"status": "ERROR_ACTION", "status_det": "ACCESS_DENIED"})
    )
    await harness.send("https://x.example", chat=GROUP, author=OTHER, message_id="1")
    assert harness.app.dispatcher.event_metrics["moderation.automod"].errors == 0


async def test_mod_commands(harness: Harness) -> None:
    make_admin(harness.fake)
    await harness.send(".mod on", chat=GROUP)
    assert "on" in harness.last()
    await harness.send(".modconfig flood_limit 4", chat=GROUP, message_id="501")
    assert (await harness.app.repos.groups.settings(GROUP)).flood_limit == 4
    await harness.send(".modconfig flood_limit 999", chat=GROUP, message_id="502")
    assert "Invalid" in harness.last()
    await harness.send(".modconfig rules x", chat=GROUP, message_id="503")
    assert "no setting" in harness.last()
    await harness.send(".addword spam word", chat=GROUP, message_id="504")
    await harness.send(".words", chat=GROUP, message_id="505")
    assert "spam word" in harness.last()
    await harness.send(".delword spam word", chat=GROUP, message_id="506")
    await harness.send(".addlinkrule example.com allow", chat=GROUP, message_id="507")
    await harness.send(".addlinkrule", chat=GROUP, message_id="508")
    assert "example.com" in harness.last()
    await harness.send(".dellinkrule example.com", chat=GROUP, message_id="509")
    await harness.send(f".whitelist add {OTHER}", chat=GROUP, message_id="510")
    await harness.send(".whitelist", chat=GROUP, message_id="511")
    assert OTHER in harness.last()
    await harness.send(f".blacklist add {THIRD}", chat=GROUP, message_id="512")
    await harness.send(f".blacklist del {THIRD}", chat=GROUP, message_id="513")
    await harness.send(".modstatus", chat=GROUP, message_id="514")
    assert "flood_limit: 4" in harness.last()
    await harness.send(".setwarnlimit 5 mute", chat=GROUP, message_id="515")
    await harness.send(".warnlimit", chat=GROUP, message_id="516")
    assert "5" in harness.last() and "muted" in harness.last()
    await harness.send(".modlogs", chat=GROUP, message_id="517")
    assert "Automatic actions" in harness.last()


async def test_mod_on_requires_rights(harness: Harness) -> None:
    harness.fake.on("get_group_admin_members", {"in_chat_members": [], "has_continue": False})
    await harness.send(".mod on", chat=GROUP)
    assert "not an admin" in harness.last()


def test_link_detection() -> None:
    from userbot.core.modtools import extract_links

    assert extract_links("see https://a.b/c and www.x.com, @channel_name and site.ir") == [
        "https://a.b/c",
        "www.x.com",
        "@channel_name",
        "site.ir",
    ]
    assert extract_links("no links here, just text") == []
