"""Channels plugin commands."""

from __future__ import annotations

from tests.conftest import CHANNEL, Harness, message_doc


async def test_info_stats_create(harness: Harness) -> None:
    fake = harness.fake
    fake.on("get_channel_info", {"channel": {"channel_title": "News", "count_members": 99, "last_message_id": "50"}})
    await harness.send(f".channelinfo {CHANNEL}")
    assert "News" in harness.last() and "99" in harness.last()
    fake.on(
        "get_messages",
        {
            "messages": [
                message_doc("a", message_id="49", time=1_700_000_000, count_seen=10),
                message_doc("b", message_id="50", time=1_700_172_800, count_seen=30),
            ]
        },
    )
    await harness.send(".cstats", chat=CHANNEL, message_id="501")
    assert "20" in harness.last() and "1.0" in harness.last()
    fake.on("add_channel", {"channel": {"channel_guid": CHANNEL}})
    await harness.send('.createchannel "Daily" Notes every day', message_id="502")
    assert fake.called("add_channel")[0][0] == ("Daily", "Notes every day")
    await harness.send(".channelinfo", message_id="503")
    assert "Use this in a channel" in harness.last()


async def test_post_reply_history_search(harness: Harness) -> None:
    fake = harness.fake
    await harness.send(f".channelpost {CHANNEL} Hello **world**")
    assert fake.called("send_message")[0][0][:2] == (CHANNEL, "Hello **world**")
    await harness.send(f".creply {CHANNEL} 42 follow up", message_id="501")
    assert fake.called("send_message")[1][1]["reply_to_message_id"] == "42"
    fake.on("get_channel_info", {"channel": {"last_message_id": "50"}})
    fake.on("get_messages", {"messages": [message_doc("post text", message_id="50")]})
    await harness.send(f".chistory {CHANNEL} 5", message_id="502")
    assert "post text" in harness.last()
    fake.on("search_chat_messages", {"messages": [message_doc("found", message_id="7")]})
    await harness.send(f".csearch {CHANNEL} found", message_id="503")
    assert fake.called("search_chat_messages")[0][0] == (CHANNEL, "found")


async def test_admins_members_invite_pin_forward_settings(harness: Harness) -> None:
    fake = harness.fake
    fake.on("get_channel_admin_members", {"in_chat_members": [{"member_guid": "u0a", "first_name": "Boss"}]})
    await harness.send(f".channeladmins {CHANNEL}")
    assert "Boss" in harness.last()
    fake.on("get_channel_all_members", {"in_chat_members": [{"member_guid": "u0b", "first_name": "Fan"}]})
    await harness.send(f".channelmembers {CHANNEL} fan", message_id="501")
    assert fake.called("get_channel_all_members")[0][0] == (CHANNEL, "fan")
    fake.on("get_channel_link", {"join_link": "https://rubika.ir/joinc/AB"})
    await harness.send(f".channelinvite {CHANNEL}", message_id="502")
    assert "joinc/AB" in harness.last()
    await harness.send(f".channelpin {CHANNEL} 12", message_id="503")
    assert fake.called("set_pin_message")[0][0] == (CHANNEL, "12", "Pin")
    await harness.send(f".channelunpin {CHANNEL} 12", message_id="504")
    assert fake.called("set_pin_message")[1][0] == (CHANNEL, "12", "Unpin")
    await harness.send(f".cforward {CHANNEL}", reply_to="400", message_id="505")
    assert fake.called("forward_messages")[0][0][1] == CHANNEL
    await harness.send(f".csettings {CHANNEL} sign on", message_id="506")
    assert fake.called("edit_channel_info")[0][1] == {"sign_messages": True}
    await harness.send(f".csettings {CHANNEL} type public", message_id="507")
    assert fake.called("edit_channel_info")[1][1] == {"channel_type": "Public"}
    await harness.send(f".csettings {CHANNEL} history hidden", message_id="508")
    assert fake.called("edit_channel_info")[2][1] == {"chat_history_for_new_members": "Hidden"}
    await harness.send(f".csettings {CHANNEL} colour red", message_id="509")
    assert "Usage" in harness.last()
