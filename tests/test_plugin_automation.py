"""Automation plugin: rules engine, limits, tasks, reminders and auto formatting."""

from __future__ import annotations

import time

from tests.conftest import GROUP, OTHER, OWNER, THIRD, Harness, message_doc
from userbot.plugins.automation import engine


async def test_rules_do_nothing_until_master_switch(harness: Harness) -> None:
    await harness.send(".addreply here hello | Hi {name}!", chat=GROUP)
    assert "Automation is off" in harness.last()
    await harness.send("hello there", chat=GROUP, author=OTHER, message_id="501")
    assert all("Hi" not in text for text in harness.texts())
    await harness.send(".autoreply on", message_id="502")
    harness.fake.on("get_info", {"user": {"first_name": "Ali"}})
    await harness.send("hello there", chat=GROUP, author=OTHER, message_id="503")
    assert harness.last() == "Hi Ali!"
    await harness.send("hello again", chat=GROUP, author=OTHER, message_id="504")
    assert harness.texts().count("Hi Ali!") == 1


async def test_private_scope_exact_and_regex(harness: Harness) -> None:
    await harness.app.prefs.set("automation_enabled", True)
    await harness.send(".addreply private price --exact | See the pinned list")
    await harness.send(".addreply private ^order\\s+\\d+$ --regex | We got your order")
    await harness.send("price", chat=OTHER, author=OTHER, message_id="501")
    await harness.send("the price?", chat=THIRD, author=THIRD, message_id="502")
    await harness.send("order 42", chat=THIRD, author=THIRD, message_id="503")
    await harness.send("price", chat=GROUP, author=OTHER, message_id="504")
    replies = [text for text in harness.texts() if text in ("See the pinned list", "We got your order")]
    assert replies == ["See the pinned list", "We got your order"]
    await harness.send(".replies", message_id="505")
    assert "exact:price" in harness.last()
    await harness.send(".addreply private x --regex | (", message_id="506")
    await harness.send(".addreply private ( --regex | x", message_id="507")
    assert "Invalid" in harness.last()


async def test_any_trigger_has_long_cooldown_and_limits(harness: Harness) -> None:
    await harness.app.prefs.set("automation_enabled", True)
    await harness.app.prefs.set("automation_chat_limit", 1)
    await harness.send(".addreply private * | I am away --cooldown=1")
    rule = (await harness.app.repos.rules.find(kind="reply"))[0]
    assert rule.cooldown == 300 and rule.match_type == "any"
    await harness.send("hi", chat=OTHER, author=OTHER, message_id="501")
    engine.limits.cooldowns = type(engine.limits.cooldowns)()
    await harness.send("hi", chat=OTHER, author=OTHER, message_id="502")
    assert harness.texts().count("I am away") == 1


async def test_bots_own_messages_and_channels_are_ignored(harness: Harness) -> None:
    await harness.app.prefs.set("automation_enabled", True)
    await harness.send(".addreply private * | away")
    await harness.send(
        "hi", chat="b0bot000000000000000000000000", author="b0bot000000000000000000000000", message_id="501"
    )
    await harness.send("my own words", chat=OTHER, author=OWNER, message_id="502")
    assert "away" not in harness.texts()


async def test_delreply_and_toggle(harness: Harness) -> None:
    await harness.send(".addreply private hey | yo")
    rule = (await harness.app.repos.rules.find(kind="reply"))[0]
    await harness.send(f".automations off {rule.id}", message_id="501")
    assert not (await harness.app.repos.rules.get(rule.id)).enabled
    await harness.send(f".automationinfo {rule.id}", message_id="502")
    assert "contains: hey" in harness.last()
    await harness.send(".automations", message_id="503")
    assert "Automation" in harness.last()
    await harness.send(f".delreply {rule.id}", message_id="504")
    assert await harness.app.repos.rules.get(rule.id) is None


async def test_autosave_and_autoforward(harness: Harness) -> None:
    fake = harness.fake
    await harness.app.prefs.set("automation_enabled", True)
    await harness.send(".autosave add invoice", chat=GROUP)
    await harness.send(f".autoforward add {THIRD} urgent", chat=GROUP, message_id="501")
    await harness.send(f".autoforward add {GROUP}", chat=GROUP, message_id="502")
    assert "cannot be this chat" in harness.last()
    await harness.send("new invoice attached", chat=GROUP, author=OTHER, message_id="503")
    await harness.send("this is urgent", chat=GROUP, author=OTHER, message_id="504")
    forwards = [args for args, _ in fake.called("forward_messages")]
    assert forwards == [(GROUP, OWNER, ["503"]), (GROUP, THIRD, ["504"])]
    await harness.send(".autosave", chat=GROUP, message_id="505")
    assert "invoice" in harness.last()


async def test_autofilter_and_autoformat(harness: Harness) -> None:
    from tests.test_plugin_groups import make_admin

    make_admin(harness.fake)
    await harness.send(".autofilter on", chat=GROUP)
    settings = await harness.app.repos.groups.settings(GROUP)
    assert settings.word_filter and settings.mod_enabled
    await harness.send(".autoformat on", message_id="501")
    await harness.send("this is **bold** text", message_id="502")
    assert harness.fake.called("edit_message")[-1][0] == (OTHER, "502", "this is **bold** text")
    edits = len(harness.fake.called("edit_message"))
    await harness.send("plain text", message_id="503")
    assert len(harness.fake.called("edit_message")) == edits


async def test_tasks_lifecycle(harness: Harness) -> None:
    await harness.send(".addtask every 5m here hello")
    assert "at most every" in harness.last()
    await harness.send(".addtask every 1h here hourly ping", message_id="501")
    assert "scheduled" in harness.last()
    job = (await harness.app.repos.jobs.of_kind("autotask"))[0]
    await harness.app.scheduler.run_due(time.time() + 7200)
    assert "hourly ping" not in harness.texts()
    await harness.app.prefs.set("automation_enabled", True)
    await harness.app.repos.jobs.reschedule(job.id, time.time() - 1)
    await harness.app.scheduler.run_due()
    assert "hourly ping" in harness.texts()
    await harness.send(f".autotask off {job.id}", message_id="502")
    assert not (await harness.app.repos.jobs.get(job.id)).enabled
    await harness.send(f".autotask on {job.id}", message_id="503")
    await harness.send(".autotask", message_id="504")
    assert "hourly ping" in harness.last()
    await harness.send(f".deltask {job.id}", message_id="505")
    assert not (await harness.app.repos.jobs.get(job.id)).enabled
    await harness.send(".addtask daily 25:99 here x", message_id="506")
    assert "Invalid" in harness.last()


async def test_reminders(harness: Harness) -> None:
    await harness.send(".remind 10m drink water")
    assert "Reminder" in harness.last()
    await harness.send(".remind --daily=08:30 stretch", message_id="501")
    await harness.send(".remind 1h check mail --every=1d", message_id="502")
    jobs = await harness.app.repos.jobs.active("reminder")
    assert len(jobs) == 3 and {job.chat_guid for job in jobs} == {OWNER}
    assert any(job.daily_time == "08:30" for job in jobs) and any(job.interval == 86400 for job in jobs)
    await harness.send(".reminders", message_id="503")
    assert "drink water" in harness.last()
    await harness.app.scheduler.run_due(time.time() + 700)
    assert any("Reminder: drink water" in text for text in harness.texts())
    await harness.send(f".cancelreminder {jobs[-1].id}", message_id="504")
    assert "cancelled" in harness.last()
    await harness.send(".remind soon x", message_id="505")
    assert "Invalid" in harness.last()


async def test_rule_limit(harness: Harness) -> None:
    from userbot.plugins.automation import rules

    rules.MAX_RULES["autoforward"] = 1
    try:
        await harness.send(f".autoforward add {THIRD}", chat=GROUP)
        await harness.send(f".autoforward add {OTHER}", chat=GROUP, message_id="501")
        assert "At most 1" in harness.last()
    finally:
        rules.MAX_RULES["autoforward"] = 5


def test_text_matching() -> None:
    from userbot.database.models import Rule

    rule = Rule(1, "reply", "private", None, "Hi", "contains", "x", None, True, 60)
    assert engine.text_matches(rule, "oh hi there", False)
    rule.match_type = "media"
    assert engine.text_matches(rule, "", True) and not engine.text_matches(rule, "hi", False)
    rule.match_type, rule.trigger = "regex", "("
    assert not engine.text_matches(rule, "(", False)
    assert message_doc("x")["text"] == "x"
