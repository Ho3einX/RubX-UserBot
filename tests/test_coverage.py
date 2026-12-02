"""Hardening: every requested command is implemented or explicitly omitted; permissions and docs hold."""

from __future__ import annotations

import re
from pathlib import Path

from tests.conftest import GROUP, OTHER, Harness
from userbot.config.permissions import Level

ROOT = Path(__file__).resolve().parent.parent
REQUESTED = {
    "system": "help commands plugins plugininfo enable disable reload restart shutdown ping stats status uptime version "
    "info logs debug config setprefix prefix backup restore export import cleanup cache performance tasks cancel "
    "language theme errors health",
    "account": "me profile myid username name bio avatar setavatar contacts blocked block unblock sessions accountinfo "
    "chatlist dialogs online lastseen",
    "messaging": "say reply edit delete forward copy pin unpin react unreact markdown html bold italic code spoiler quote "
    "link mention id msginfo history search find translate count charcount wordcount save note notes clear schedule",
    "groups": "groupinfo members memberinfo admins invitelink join leave creategroup renamegroup setdescription setphoto "
    "setrules rules welcome goodbye mute unmute kick ban unban warn unwarn warnings clearwarnings slowmode lock unlock "
    "lockdown unlockall antispam antiflood antiforward antilink antifake antibot filter filters addfilter removefilter "
    "purge clean report reports audit adminlist",
    "channels": "channelinfo channelstats createchannel channeladmins channelmembers channelinvite channelpost "
    "channelpostreply channelhistory channelsearch channelpin channelunpin channelforward channelsettings",
    "automation": "autoreply addreply delreply replies autotask addtask deltask tasks remind reminders cancelreminder "
    "autosave autoforward autofilter automations automationinfo",
    "moderation": "mod modstatus modconfig addword delword words addlinkrule dellinkrule whitelist blacklist modlogs "
    "warnlimit setwarnlimit",
    "media": "photo video audio voice document download upload fileinfo mediainfo thumbnail sticker profilepic compress "
    "convert extractaudio gifinfo",
    "utilities": "time date weather calc random choose uuid qr base64 urlencode urldecode hash json password timer "
    "stopwatch remind poll location contact ipinfo useragent",
    "fun": "joke quote fact 8ball coin dice rps reverse emojify mock flip countdown love rate choose",
    "rubino": "rubino rprofile rpages rposts rpost rcomments rprofileinfo rupload",
}
OMITTED = {"antifake", "location", "contact"}
RENAMED = {("fun", "quote"): "quotes"}


async def test_every_requested_command_is_implemented_or_omitted(harness: Harness) -> None:
    registry = harness.app.registry
    missing = []
    for category, names in REQUESTED.items():
        for name in names.split():
            if name in OMITTED:
                assert registry.resolve(name) is None, f"{name} must not be faked"
                continue
            target = RENAMED.get((category, name), name)
            if registry.resolve(target) is None:
                missing.append(f"{category}.{name}")
    assert not missing, missing


def test_omissions_are_documented() -> None:
    plan = (ROOT / "docs" / "PLAN.md").read_text(encoding="utf-8")
    commands = (ROOT / "docs" / "COMMANDS.md").read_text(encoding="utf-8")
    for name in OMITTED:
        assert f".{name}" in plan and f".{name}" in commands


async def test_owner_commands_are_invisible_to_strangers(harness: Harness) -> None:
    specs = [spec for spec in harness.app.registry.all() if spec.permission >= Level.OWNER]
    assert len(specs) > 100
    for index, spec in enumerate(specs):
        await harness.send(f".{spec.name} x", chat=GROUP, author=OTHER, message_id=str(10_000 + index))
    assert harness.fake.calls == [], harness.fake.names()[:5]


async def test_every_command_is_described_in_both_languages(harness: Harness) -> None:
    for spec in harness.app.registry.all():
        assert spec.description and spec.description_fa, spec.name
        assert spec.category in REQUESTED or spec.category == "system", spec.name
        if spec.min_args:
            assert spec.usage, spec.name
        assert harness.app.i18n.has(f"cat.{spec.category}"), spec.category


async def test_commands_reference_is_complete(harness: Harness) -> None:
    text = (ROOT / "docs" / "COMMANDS.md").read_text(encoding="utf-8")
    documented = set(re.findall(r"^\| `\.([^` ]+)", text, re.MULTILINE)) - OMITTED
    registered = {spec.name for spec in harness.app.registry.all()}
    assert registered == documented, sorted(registered ^ documented)


async def test_responses_never_contain_session_secrets(harness: Harness) -> None:
    from userbot.core.logger import secrets

    secrets.add(harness.fake.auth)
    await harness.send(f".say {harness.fake.auth}")
    await harness.send(f".calc 1 --x={harness.fake.auth}", message_id="501")
    for text in harness.texts():
        if text != harness.fake.auth:
            assert harness.fake.auth not in text
    await harness.send(f".note k {harness.fake.auth}", message_id="502")
    await harness.send(".note k", message_id="503")
    assert harness.fake.auth not in harness.last()
