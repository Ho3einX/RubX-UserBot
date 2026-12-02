"""Messaging plugin commands."""

from __future__ import annotations

import time

from rubx.enums import ReactionType

from tests.conftest import GROUP, OTHER, OWNER, Harness, message_doc


async def test_say_reply_edit_delete(harness: Harness) -> None:
    fake = harness.fake
    await harness.send(".say **hello** world")
    assert fake.called("send_message")[0][0][:2] == (OTHER, "**hello** world")
    assert fake.called("delete_messages")[0][0] == (OTHER, ["500"])
    await harness.send(".reply thanks", reply_to="400", message_id="501")
    assert fake.called("send_message")[1][1]["reply_to_message_id"] == "400"
    harness.reply_with(message_doc("old", author=OWNER))
    await harness.send(".edit new text", reply_to="400", message_id="502")
    assert fake.called("edit_message")[0][0][:3] == (OTHER, "400", "new text")
    harness.reply_with(message_doc("theirs", author=OTHER))
    await harness.send(".edit x", reply_to="400", message_id="503")
    assert "own messages" in harness.last()
    await harness.send(".delete", reply_to="400", message_id="504")
    assert fake.called("delete_messages")[-2][0] == (OTHER, ["400"])


async def test_delete_in_group_checks_admin_rights(harness: Harness) -> None:
    fake = harness.fake
    harness.reply_with(message_doc("x", author=OTHER))
    fake.on("get_group_admin_members", {"in_chat_members": [], "has_continue": False})
    await harness.send(".delete", chat=GROUP, reply_to="400")
    assert "not an admin" in harness.last()
    harness.app.cache.invalidate()
    fake.on(
        "get_group_admin_members",
        {"in_chat_members": [{"member_guid": OWNER, "join_type": "Admin"}], "has_continue": False},
    )
    fake.on("get_group_admin_access_list", {"access_list": ["PinMessages"]})
    await harness.send(".delete", chat=GROUP, reply_to="400", message_id="501")
    assert "DeleteGlobalAllMessages" in harness.last()
    await harness.send(".pin", chat=GROUP, reply_to="400", message_id="502")
    assert fake.called("set_pin_message")[0][0] == (GROUP, "400", "Pin")


async def test_forward_copy_save(harness: Harness) -> None:
    fake = harness.fake
    await harness.send(".forward me", reply_to="400")
    assert fake.called("forward_messages")[0][0] == (OTHER, OWNER, ["400"])
    fake.on("get_object_by_username", {"user": {"user_guid": "u0target000000000000000000000000"}})
    await harness.send(".forward @target", reply_to="400", message_id="501")
    assert fake.called("forward_messages")[1][0][1] == "u0target000000000000000000000000"
    harness.reply_with(message_doc("copy me"))
    await harness.send(f".copy {GROUP}", reply_to="400", message_id="502")
    assert fake.called("send_message")[0][0][:2] == (GROUP, "copy me")
    await harness.send(".save", reply_to="400", message_id="503")
    assert fake.called("forward_messages")[-1][0] == (OTHER, OWNER, ["400"])


async def test_reactions(harness: Harness) -> None:
    await harness.send(".react 🔥", reply_to="400")
    assert harness.fake.called("add_reaction")[0][0] == (OTHER, "400", int(ReactionType.FIRE))
    await harness.send(".unreact like", reply_to="400", message_id="501")
    assert harness.fake.called("remove_reaction")[0][0] == (OTHER, "400", int(ReactionType.LIKE))
    await harness.send(".react nonsense", reply_to="400", message_id="502")
    assert "Unknown reaction" in harness.last()
    await harness.send(".react list", message_id="503")
    assert "🔥" in harness.last()


async def test_formatting_commands(harness: Harness) -> None:
    await harness.send(".bold hi")
    await harness.send(".italic hi", message_id="501")
    await harness.send(".code x = 1", message_id="502")
    await harness.send(".spoiler secret", message_id="503")
    await harness.send(".quote a\nb", message_id="504")
    await harness.send(".link https://rubika.ir Rubika site", message_id="505")
    await harness.send(f".mention {OTHER} buddy", message_id="506")
    await harness.send(".html <b>x</b>", message_id="507")
    await harness.send(".link ftp://x y", message_id="508")
    sent = [args[1] for args, _ in harness.fake.called("send_message")]
    assert sent[:7] == [
        "**hi**",
        "__hi__",
        "`x = 1`",
        "||secret||",
        "> a\n> b",
        "[Rubika site](https://rubika.ir)",
        f"[buddy]({OTHER})",
    ]
    assert harness.fake.called("send_message")[7][1]["parse_mode"] == "html"
    assert "Invalid" in harness.last()


async def test_id_msginfo_history_search_find(harness: Harness) -> None:
    fake = harness.fake
    harness.reply_with(
        message_doc("hello", time=1700000000, file_inline={"type": "File", "file_name": "a.pdf", "size": 2048})
    )
    await harness.send(".id", reply_to="400")
    assert GROUP not in harness.last() and "400" in harness.last()
    await harness.send(".msginfo", reply_to="400", message_id="501")
    assert "a.pdf" in harness.last() and "2.0 KB" in harness.last()
    fake.on("get_messages", {"messages": [message_doc("one", message_id="1"), message_doc("two", message_id="2")]})
    await harness.send(".history 5", message_id="502")
    assert "one" in harness.last() and "two" in harness.last()
    assert fake.called("get_messages")[0][0] == (OTHER, "502", 6)
    fake.on("search_chat_messages", {"messages": [message_doc("found it", message_id="3")]})
    await harness.send(".search found", message_id="503")
    assert "found it" in harness.last()
    fake.on("search_global_objects", {"objects": [{"title": "News", "username": "news", "object_guid": "c0x"}]})
    await harness.send(".find news", message_id="504")
    assert "@news" in harness.last()


async def test_counters(harness: Harness) -> None:
    await harness.send(".count hello big world")
    assert "3" in harness.last()
    await harness.send(".charcount abc", message_id="501")
    assert "3 characters" in harness.last()
    harness.reply_with(message_doc("one two"))
    await harness.send(".wordcount", reply_to="400", message_id="502")
    assert "2 words" in harness.last()


async def test_translate_uses_external_service(harness: Harness) -> None:
    await harness.send(".translate fa hello")
    assert "disabled" in harness.last()
    harness.app.http.enabled = True
    calls = []

    async def fake_get_json(url: str, params: dict[str, str] | None = None) -> dict[str, object]:
        calls.append(params)
        return {"responseData": {"translatedText": "سلام"}}

    harness.app.http.get_json = fake_get_json
    await harness.send(".tr fa hello", message_id="501")
    assert "سلام" in harness.last() and calls[0] == {"q": "hello", "langpair": "en|fa"}
    await harness.send(".tr en سلام", message_id="502")
    assert calls[1]["langpair"] == "fa|en"
    await harness.send(".tr xyz hi", message_id="503")
    assert "Invalid" in harness.last()


async def test_notes(harness: Harness) -> None:
    await harness.send(".note todo buy milk")
    assert "saved" in harness.last()
    await harness.send(".note todo", message_id="501")
    assert harness.last() == "buy milk"
    harness.reply_with(message_doc("from reply"))
    await harness.send(".note other", reply_to="400", message_id="502")
    await harness.send(".notes", message_id="503")
    assert "todo" in harness.last() and "other" in harness.last()
    await harness.send(".note del todo", message_id="504")
    assert await harness.app.repos.notes.get("todo") is None
    await harness.send(".note bad/name x", message_id="505")
    assert "note name" in harness.last()


async def test_schedule_and_delivery(harness: Harness) -> None:
    await harness.send(".schedule 10m remember this")
    assert "scheduled" in harness.last()
    jobs = await harness.app.repos.jobs.active("message")
    assert len(jobs) == 1 and jobs[0].payload == {"text": "remember this"}
    await harness.send(".schedule 10m remember this", message_id="501")
    assert "already exists" in harness.last() or "scheduled" in harness.last()
    await harness.send(".schedule list", message_id="502")
    assert "remember this" in harness.last()
    await harness.app.scheduler.run_due(time.time() + 3600)
    assert "remember this" in harness.texts()
    await harness.send(".schedule yesterday x", message_id="503")
    assert "Invalid" in harness.last()
    await harness.send('.schedule "2020-01-01 10:00" x', message_id="504")
    assert "past" in harness.last()


async def test_non_owner_cannot_run_owner_commands(harness: Harness) -> None:
    await harness.send(".say hi", author=OTHER, chat=GROUP)
    assert harness.fake.calls == []
