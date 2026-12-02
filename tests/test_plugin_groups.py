"""Groups plugin commands and handlers."""

from __future__ import annotations

from typing import Any

from tests.conftest import GROUP, OTHER, OWNER, THIRD, FakeRubX, Harness, message_doc

ADMIN = "u0admin000000000000000000000000"


def make_admin(fake: FakeRubX, creator: bool = True, rights: list[str] | None = None) -> None:
    fake.on(
        "get_group_admin_members",
        {
            "in_chat_members": [
                {"member_guid": OWNER, "join_type": "Creator" if creator else "Admin", "first_name": "Me"},
                {"member_guid": ADMIN, "join_type": "Admin", "first_name": "Helper"},
            ],
            "has_continue": False,
        },
    )
    fake.on("get_group_admin_access_list", {"access_list": rights or []})


async def test_info_members_admins(harness: Harness) -> None:
    fake = harness.fake
    make_admin(fake)
    fake.on("get_group_info", {"group": {"group_title": "Team", "count_members": 12, "slow_mode": 0}})
    await harness.send(".groupinfo", chat=GROUP)
    assert "Team" in harness.last() and "12" in harness.last()
    fake.on("get_group_all_members", {"in_chat_members": [{"member_guid": OTHER, "first_name": "Ali"}]})
    await harness.send(".members ali", chat=GROUP, message_id="501")
    assert "Ali" in harness.last()
    assert fake.called("get_group_all_members")[0][0] == (GROUP, "ali")
    await harness.send(".admins", chat=GROUP, message_id="502")
    assert "Helper" in harness.last()
    fake.on("get_group_admin_access_list", {"access_list": ["BanMember"]})
    await harness.send(".adminlist", chat=GROUP, message_id="503")
    assert "all rights" in harness.last() and "BanMember" in harness.last()
    await harness.send(f".memberinfo {OTHER}", chat=GROUP, message_id="504")
    assert "Warnings" in harness.last()
    await harness.send(".groupinfo", message_id="505")
    assert "only works" in harness.last()


async def test_invitelink_join_leave(harness: Harness) -> None:
    fake = harness.fake
    make_admin(fake)
    fake.on("get_group_link", {"join_link": "https://rubika.ir/joing/ABC"})
    await harness.send(".invitelink", chat=GROUP)
    assert "joing/ABC" in harness.last()
    fake.on("set_group_link", {"join_link": "https://rubika.ir/joing/NEW"})
    await harness.send(".invitelink new", chat=GROUP, message_id="501")
    await harness.send(".confirm", chat=GROUP, message_id="502")
    assert "joing/NEW" in harness.last()
    await harness.send(".join https://rubika.ir/joing/ABCDEF", message_id="503")
    assert fake.called("join_group")
    await harness.send(".join https://rubika.ir/joinc/ABCDEF", message_id="504")
    assert fake.called("join_channel_by_link") and len(fake.called("join_group")) == 1
    await harness.send(".join c0chan000000000000000000000000", message_id="505")
    assert fake.called("join_channel_action")[0][0][1] == "Join"
    await harness.send(".join nonsense", message_id="506")
    assert "Unsupported" in harness.last()
    await harness.send(".leave", chat=GROUP, message_id="507")
    assert not fake.called("leave_chat")
    await harness.send(".confirm", chat=GROUP, message_id="508")
    assert fake.called("leave_chat")[0][0] == (GROUP,)


async def test_creategroup_limits_members(harness: Harness) -> None:
    fake = harness.fake
    fake.on("add_group", {"group": {"group_guid": GROUP}})
    await harness.send(f'.creategroup "My Team" {OTHER} {THIRD}')
    assert fake.called("add_group")[0][0] == ("My Team", [OTHER, THIRD])
    many = " ".join(f"u0{i:029d}" for i in range(6))
    await harness.send(f'.creategroup "Big" {many}', message_id="501")
    assert "At most 5" in harness.last()


async def test_settings_commands_check_rights(harness: Harness) -> None:
    fake = harness.fake
    make_admin(fake, creator=False, rights=["PinMessages"])
    await harness.send(".renamegroup New name", chat=GROUP)
    assert "ChangeInfo" in harness.last()
    harness.app.cache.invalidate()
    make_admin(fake)
    await harness.send(".renamegroup New name", chat=GROUP, message_id="501")
    assert fake.called("edit_group_info")[0][1] == {"title": "New name"}
    await harness.send(".setdesc About us", chat=GROUP, message_id="502")
    assert fake.called("edit_group_info")[1][1] == {"description": "About us"}
    await harness.send(".slowmode 30", chat=GROUP, message_id="503")
    assert fake.called("edit_group_info")[2][1] == {"slow_mode": 30}
    await harness.send(".slowmode 7", chat=GROUP, message_id="504")
    assert "Allowed" in harness.last()
    harness.reply_with(message_doc(None, file_inline={"type": "Image", "file_name": "p.jpg", "size": 5}))
    await harness.send(".setphoto", chat=GROUP, reply_to="400", message_id="505")
    assert fake.called("upload_avatar")[0][0][0] == GROUP


async def test_rules_welcome_and_greeting_handler(harness: Harness) -> None:
    fake = harness.fake
    await harness.send(".setrules Be kind\nNo spam", chat=GROUP)
    await harness.send(".rules", chat=GROUP, author=OTHER, message_id="501")
    assert "Be kind" in harness.last()
    await harness.send(".welcome Hello {name}, welcome to {group}!", chat=GROUP, message_id="502")
    fake.on(
        "get_info",
        lambda guid, **kw: {"user": {"first_name": "Sara"}} if guid.startswith("u0") else {"group": {"title": "Team"}},
    )
    event: dict[str, Any] = {
        "type": "Event",
        "event_data": {"type": "JoinedGroupByLink", "performer_object": {"object_guid": THIRD, "type": "User"}},
    }
    await harness.send(None, chat=GROUP, author=THIRD, message_id="503", extra=event)
    assert harness.last() == "Hello Sara, welcome to Team!"
    await harness.send(".welcome off", chat=GROUP, message_id="504")
    before = len(harness.texts())
    await harness.send(None, chat=GROUP, author=THIRD, message_id="505", extra=event)
    assert len(harness.texts()) == before
    await harness.send(".goodbye on", chat=GROUP, message_id="506")
    assert "Set the goodbye text first" in harness.last()


async def test_mute_kick_ban_and_admin_protection(harness: Harness) -> None:
    fake = harness.fake
    make_admin(fake)
    await harness.send(f".mute {OTHER} 10m", chat=GROUP)
    assert "muted" in harness.last()
    assert await harness.app.repos.groups.in_list(GROUP, OTHER, "muted")
    assert (await harness.app.repos.groups.settings(GROUP)).mod_enabled
    await harness.send(f".unmute {OTHER}", chat=GROUP, message_id="501")
    assert not await harness.app.repos.groups.in_list(GROUP, OTHER, "muted")
    await harness.send(f".ban {ADMIN}", chat=GROUP, message_id="502")
    assert "admins" in harness.last()
    await harness.send(f".ban {OTHER} spam", chat=GROUP, message_id="503")
    assert not fake.called("ban_group_member")
    await harness.send(".confirm", chat=GROUP, message_id="504")
    assert fake.called("ban_group_member")[0][0] == (GROUP, OTHER)
    await harness.send(f".kick {OTHER} --yes", chat=GROUP, message_id="505")
    assert len(fake.called("unban_group_member")) == 1
    logs = await harness.app.repos.groups.logs(GROUP)
    assert [item.action for item in logs][:2] == ["kick", "ban"]


async def test_warnings_escalate(harness: Harness) -> None:
    fake = harness.fake
    make_admin(fake)
    await harness.send(".setwarnlimit 2 kick", chat=GROUP)
    await harness.send(f".warn {OTHER} rude", chat=GROUP, message_id="501")
    assert "(1/2)" in harness.last()
    harness.reply_with(message_doc("x", author=OTHER))
    await harness.send(".warn again", chat=GROUP, reply_to="400", message_id="502")
    assert "kicked" in harness.last()
    assert fake.called("ban_group_member") and fake.called("unban_group_member")
    assert await harness.app.repos.groups.warning_count(GROUP, OTHER) == 0
    await harness.send(f".warn {OTHER}", chat=GROUP, message_id="503")
    await harness.send(f".warnings {OTHER}", chat=GROUP, message_id="504")
    assert "1/2" in harness.last()
    await harness.send(f".unwarn {OTHER}", chat=GROUP, message_id="505")
    assert "now 0" in harness.last()
    await harness.send(f".clearwarnings {OTHER}", chat=GROUP, message_id="506")


async def test_locks_lockdown_switches(harness: Harness) -> None:
    fake = harness.fake
    make_admin(fake)
    await harness.send(".lock sticker", chat=GROUP)
    settings = await harness.app.repos.groups.settings(GROUP)
    assert settings.locks == ["sticker"] and settings.mod_enabled
    await harness.send(".lock nonsense", chat=GROUP, message_id="501")
    assert "Lock types" in harness.last()
    await harness.send(".antilink on", chat=GROUP, message_id="502")
    assert (await harness.app.repos.groups.settings(GROUP)).antilink
    fake.on("get_group_default_access", {"access_list": ["SendMessages", "ViewMembers"]})
    await harness.send(".lockdown", chat=GROUP, message_id="503")
    await harness.send(".confirm", chat=GROUP, message_id="504")
    assert fake.called("set_group_default_access")[0][0] == (GROUP, ["ViewMembers"])
    await harness.send(".unlockall", chat=GROUP, message_id="505")
    assert fake.called("set_group_default_access")[1][0] == (GROUP, ["SendMessages", "ViewMembers"])
    assert (await harness.app.repos.groups.settings(GROUP)).locks == []


async def test_purge_and_clean(harness: Harness) -> None:
    fake = harness.fake
    make_admin(fake)
    fake.on(
        "get_messages",
        {
            "messages": [
                message_doc("a", message_id="98"),
                message_doc("b", message_id="100"),
                message_doc("c", author=OWNER, message_id="101"),
                message_doc("d", message_id="102"),
            ]
        },
    )
    await harness.send(".purge", chat=GROUP, reply_to="100", message_id="103")
    await harness.send(".confirm", chat=GROUP, message_id="104")
    assert fake.called("delete_messages")[0][0] == (GROUP, ["100", "101", "102", "103"])
    await harness.send(".clean 5 --yes", chat=GROUP, message_id="105")
    assert fake.called("delete_messages")[-1][0] == (GROUP, ["101", "105"])


async def test_filters_and_handler(harness: Harness) -> None:
    fake = harness.fake
    await harness.send(".addfilter سلام | علیک سلام", chat=GROUP)
    assert "Filters are off" in harness.last()
    await harness.send(".filter on", chat=GROUP, message_id="501")
    await harness.send("سلام دوستان", chat=GROUP, author=OTHER, message_id="502")
    assert harness.last() == "علیک سلام"
    count = len(harness.texts())
    await harness.send("سلام", chat=GROUP, author=OTHER, message_id="503")
    assert len(harness.texts()) == count
    await harness.send("سلامتی", chat=GROUP, author=THIRD, message_id="504")
    await harness.send(".filters", chat=GROUP, message_id="505")
    assert "سلام" in harness.last()
    await harness.send(".removefilter سلام", chat=GROUP, message_id="506")
    assert await harness.app.repos.rules.find(kind="filter") == []
    assert fake.called("send_message")


async def test_reports_flow(harness: Harness) -> None:
    fake = harness.fake
    harness.reply_with(message_doc("bad", author=THIRD))
    await harness.send(".report spam", chat=GROUP, author=ADMIN, reply_to="400")
    assert not harness.texts()
    await harness.send(".reports on", chat=GROUP, message_id="501")
    await harness.send(".report spam", chat=GROUP, author=OTHER, reply_to="400", message_id="502")
    sent = fake.called("send_message")
    assert sent[-2][0][0] == OWNER and "Report #1" in sent[-2][0][1]
    assert "Reported" in harness.last()
    await harness.send(".reports", chat=GROUP, message_id="503")
    assert "#1" in harness.last()
    await harness.send(".reports close 1", chat=GROUP, message_id="504")
    assert "closed" in harness.last()
    await harness.send(".audit", chat=GROUP, message_id="505")
    assert "Audit" in harness.last()
