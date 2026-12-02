"""Account plugin commands."""

from __future__ import annotations

from tests.conftest import GROUP, OTHER, OWNER, Harness, message_doc

ME = {"user": {"user_guid": OWNER, "first_name": "Hossein", "last_name": "X", "username": "hossein", "bio": "hi"}}


async def test_me_profile_myid(harness: Harness) -> None:
    harness.fake.on("get_me", ME)
    await harness.send(".me")
    assert "Hossein X" in harness.last() and "@hossein" in harness.last()
    harness.fake.on("get_info", {"user": {"user_guid": OTHER, "first_name": "Ali", "last_online": 1700000000}})
    await harness.send(f".profile {OTHER}", message_id="501")
    assert "Ali" in harness.last() and "2023" in harness.last()
    harness.fake.on("get_info", {"group": {"group_guid": GROUP, "title": "Team", "count_members": 5}})
    await harness.send(f".profile {GROUP}", message_id="502")
    assert "Team" in harness.last() and "5" in harness.last()
    await harness.send(".myid", message_id="503")
    assert OWNER in harness.last()


async def test_username_name_bio(harness: Harness) -> None:
    harness.fake.on("check_user_username", {"exist": False})
    await harness.send(".username check newname")
    assert "available" in harness.last()
    await harness.send(".username bad!", message_id="501")
    assert "5-32" in harness.last()
    await harness.send(".username good_name", message_id="502")
    assert harness.fake.called("update_username")[0][0] == ("good_name",)
    await harness.send('.name Ali "Reza Zadeh"', message_id="503")
    assert harness.fake.called("update_profile")[0][1] == {"first_name": "Ali", "last_name": "Reza Zadeh"}
    await harness.send(".bio coding all day", message_id="504")
    assert harness.fake.called("update_profile")[1][1] == {"bio": "coding all day"}


async def test_avatar_and_setavatar(harness: Harness) -> None:
    harness.fake.on("get_avatars", {"avatars": [{"avatar_id": "1"}]})
    await harness.send(".avatar")
    assert harness.fake.called("send_photo")
    harness.reply_with(message_doc(None, file_inline={"type": "Image", "file_name": "a.jpg", "size": 10}))
    await harness.send(".setavatar", reply_to="400", message_id="501")
    args, kwargs = harness.fake.called("upload_avatar")[0]
    assert args[0] == "me" and kwargs["file_name"] == "avatar.jpg"
    harness.reply_with(message_doc("text only"))
    await harness.send(".setavatar", reply_to="400", message_id="502")
    assert "Reply to a photo" in harness.last()


async def test_contacts_blocked_block_unblock(harness: Harness) -> None:
    harness.fake.on("get_contacts", {"users": [{"first_name": "Sara", "user_guid": OTHER, "phone": "98912"}]})
    await harness.send(".contacts")
    assert "Sara" in harness.last() and "98912" not in harness.last()
    harness.fake.on("get_blocked_users", {"abs_users": [{"first_name": "Spam", "object_guid": OTHER}]})
    await harness.send(".blocked", message_id="501")
    assert "Spam" in harness.last()
    await harness.send(".block", chat=OTHER, message_id="502")
    assert harness.fake.called("block_user")[0][0] == (OTHER,)
    await harness.send(f".unblock {OTHER}", chat=GROUP, message_id="503")
    assert harness.fake.called("unblock_user")[0][0] == (OTHER,)
    await harness.send(f".block {OWNER}", chat=GROUP, message_id="504")
    assert "own account" in harness.last()


async def test_sessions_list_and_kill_with_confirmation(harness: Harness) -> None:
    harness.fake.on(
        "get_my_sessions",
        {"sessions": [{"key": "k1", "device_model": "Phone", "app_name": "Rubika", "last_activity": 1700000000}]},
    )
    await harness.send(".sessions")
    assert "Phone" in harness.last()
    await harness.send(".sessions kill 1", message_id="501")
    assert not harness.fake.called("terminate_session")
    await harness.send(".confirm", message_id="502")
    assert harness.fake.called("terminate_session")[0][0] == ("k1",)
    await harness.send(".sessions kill others", message_id="503")
    await harness.send(".confirm", message_id="504")
    assert harness.fake.called("terminate_other_sessions")


async def test_accountinfo_chatlist_online_lastseen(harness: Harness) -> None:
    harness.fake.on("get_me", ME)
    harness.fake.on("get_two_passcode_status", {"has_password": True})
    harness.fake.on("get_privacy_setting", {"show_my_last_online": "MyContacts"})
    await harness.send(".accountinfo")
    assert "MyContacts" in harness.last()
    harness.fake.on(
        "get_chats",
        {
            "chats": [
                {"object_guid": GROUP, "count_unseen": 3, "abs_object": {"title": "Team"}},
                {"object_guid": OTHER, "count_unseen": 0, "abs_object": {"first_name": "Ali"}},
            ]
        },
    )
    await harness.send(".dialogs unread", message_id="501")
    assert "Team (3)" in harness.last() and "Ali" not in harness.last()
    harness.fake.on("get_group_online_count", {"online_count": 7})
    await harness.send(".online", chat=GROUP, message_id="502")
    assert "7" in harness.last()
    await harness.send(".online", message_id="503")
    assert "only works" in harness.last()
    await harness.send(".lastseen set nobody", message_id="504")
    assert harness.fake.called("set_setting")[0][1] == {"show_my_last_online": "Nobody"}
    harness.fake.on("get_user_info", {"user": {"user_guid": OTHER, "last_online": 1700000000}})
    await harness.send(".lastseen", chat=OTHER, message_id="505")
    assert "2023" in harness.last()
