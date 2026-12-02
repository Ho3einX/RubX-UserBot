"""Fun and Rubino plugins."""

from __future__ import annotations

from tests.conftest import Harness, message_doc

PAGE = "0123456789abcdef01234567"
TARGET = "fedcba9876543210fedcba98"


async def test_fun_commands(harness: Harness) -> None:
    for index, text in enumerate((".joke", ".quotes", ".fact", ".8ball will it work?", ".coin", ".dice 20")):
        await harness.send(text, message_id=str(600 + index))
    out = harness.texts()
    assert out[0].startswith("😂") and out[1].startswith("💬") and out[2].startswith("🧠")
    assert out[3].startswith("🎱") and "🪙" in out[4] and "of 20" in out[5]
    await harness.send(".rps rock", message_id="700")
    assert "🪨 vs" in harness.last()
    await harness.send(".rps lizard", message_id="701")
    assert "Usage" in harness.last()
    await harness.send(".reverse abc", message_id="702")
    assert harness.last() == "cba"
    await harness.send(".mock hello world", message_id="703")
    assert harness.last() == "hElLo WoRlD"
    await harness.send(".flip hello", message_id="704")
    assert harness.last() == "ollǝɥ"
    await harness.send(".emojify I love coffee", message_id="705")
    assert harness.last() == "I love ❤️ coffee ☕"
    await harness.send(".love Ali Sara", message_id="706")
    first = harness.last()
    await harness.send(".love Sara Ali", message_id="707")
    assert harness.last() == first and first.endswith("%")
    await harness.send(".rate pizza", message_id="708")
    assert "/10" in harness.last()
    harness.reply_with(message_doc("from reply"))
    await harness.send(".reverse", reply_to="400", message_id="709")
    assert harness.last() == "ylper morf"


async def test_countdown_edits_one_message(harness: Harness) -> None:
    await harness.send(".countdown 2")
    edits = [args[2] for args, _ in harness.fake.called("edit_message")]
    assert edits == ["⏳ 2", "⏳ 1", "🚀 Done!"]
    assert not harness.fake.called("send_message")


async def test_fun_can_be_disabled(harness: Harness) -> None:
    await harness.send(".disable fun")
    assert harness.app.registry.resolve("joke") is None
    assert harness.app.registry.resolve("choose") is not None


def rubino_setup(harness: Harness) -> None:
    fake = harness.fake
    fake.on(
        "rubino.get_profile_list",
        {"profiles": [{"id": PAGE, "username": "mypage", "is_default": True, "follower_count": 7}]},
    )
    fake.on("rubino.is_exist_username", {"exist": True, "profile": {"id": TARGET}})
    fake.on(
        "rubino.get_post_by_share_link", {"post": {"id": "p1", "profile_id": TARGET, "likes_count": 3, "caption": "hi"}}
    )


async def test_rubino_pages_profiles_posts(harness: Harness) -> None:
    rubino_setup(harness)
    fake = harness.fake
    await harness.send(".rubino")
    assert "@mypage" in harness.last() and "⭐" in harness.last()
    fake.on("rubino.get_my_profile_info", {"profile": {"id": PAGE, "username": "mypage", "post_count": 4}})
    await harness.send(".rprofile", message_id="501")
    assert fake.called("rubino.get_my_profile_info")[0][0] == (PAGE,)
    fake.on("rubino.get_profile_info", {"profile": {"id": TARGET, "username": "other", "bio": "hello"}})
    await harness.send(".rprofileinfo @other", message_id="502")
    assert fake.called("rubino.get_profile_info")[0][0] == (PAGE, TARGET)
    assert "hello" in harness.last()
    fake.on("rubino.get_profile_posts", {"posts": [{"id": "p1", "likes_count": 2, "comment_count": 1, "caption": "c"}]})
    await harness.send(".rposts @other 5", message_id="503")
    args, kwargs = fake.called("rubino.get_profile_posts")[0]
    assert args == (TARGET, PAGE) and kwargs == {"limit": 5}
    await harness.send(".rpost https://rubika.ir/post/abc", message_id="504")
    assert "p1" in harness.last()
    fake.on("rubino.get_comments", {"comments": [{"content": "nice", "profile": {"username": "fan"}}]})
    await harness.send(".rcomments https://rubika.ir/post/abc", message_id="505")
    assert fake.called("rubino.get_comments")[0][0] == ("p1", PAGE, TARGET)
    assert "@fan: nice" in harness.last()


async def test_rubino_upload_needs_confirmation(harness: Harness) -> None:
    rubino_setup(harness)
    harness.reply_with(message_doc(None, file_inline={"type": "Image", "file_name": "p.jpg", "size": 3}))
    harness.fake.on("download", lambda *a, **k: b"img")
    await harness.send(".rupload sunset", reply_to="400")
    assert not harness.fake.called("rubino.add_picture")
    await harness.send(".confirm", message_id="501")
    assert harness.fake.called("rubino.add_picture")[0][0] == (PAGE, b"img", "sunset", "p.jpg")
    assert "Published" in harness.last()
    harness.reply_with(message_doc("text"))
    await harness.send(".rupload", reply_to="400", message_id="502")
    assert "photo or video" in harness.last()


async def test_rubino_without_pages(harness: Harness) -> None:
    harness.fake.on("rubino.get_profile_list", {"profiles": []})
    await harness.send(".rprofile")
    assert "no Rubino page" in harness.last()
