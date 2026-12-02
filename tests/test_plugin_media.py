"""Media plugin: sending, downloading, inspection and conversions (Pillow and ffmpeg paths)."""

from __future__ import annotations

import asyncio
import base64
import io
import shutil

import pytest

from tests.conftest import GROUP, OTHER, Harness, message_doc
from userbot.core import media_tools


def png_bytes(size: tuple[int, int] = (40, 30)) -> bytes:
    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", size, (200, 30, 30)).save(out, format="PNG")
    return out.getvalue()


def media_reply(harness: Harness, kind: str, name: str, data: bytes, **extra: object) -> None:
    inline = {"type": kind, "file_name": name, "size": len(data), "mime": extra.pop("mime", "application/octet-stream")}
    inline.update(extra)
    harness.reply_with(message_doc(None, file_inline=inline))
    harness.fake.on("download", lambda *a, **k: data)


async def test_send_local_and_url_with_path_safety(harness: Harness) -> None:
    downloads = harness.app.settings.downloads_dir
    (downloads / "pic.jpg").write_bytes(b"jpegdata")
    await harness.send(".photo pic.jpg nice view")
    args, kwargs = harness.fake.called("send_photo")[0]
    assert args[0] == OTHER and args[1].endswith("pic.jpg") and kwargs["caption"] == "nice view"
    assert callable(kwargs["callback"])
    await harness.send(".video https://example.com/v.mp4", message_id="501")
    assert harness.fake.called("send_video")[0][0][1] == "https://example.com/v.mp4"
    await harness.send(".document ../../etc/passwd", message_id="502")
    assert "downloads folder" in harness.last()
    await harness.send(".audio missing.mp3", message_id="503")
    assert "not found" in harness.last()
    await harness.send(".upload https://example.com/x", message_id="504")
    assert "downloads folder" in harness.last()
    await harness.send(".upload pic.jpg", message_id="505")
    assert harness.fake.called("send_document")
    await harness.app.prefs.set("max_upload_mb", 1)
    (downloads / "big.bin").write_bytes(b"x" * (2 * 1024 * 1024))
    await harness.send(".voice big.bin", message_id="506")
    assert "larger than" in harness.last()


async def test_download_and_info(harness: Harness) -> None:
    media_reply(harness, "File", "../report.pdf", b"%PDF-data", mime="application/pdf", thumb_inline="aGk=")
    await harness.send(".download", reply_to="400")
    saved = list(harness.app.settings.downloads_dir.glob("*report.pdf"))
    assert len(saved) == 1 and saved[0].read_bytes() == b"%PDF-data"
    assert saved[0].parent == harness.app.settings.downloads_dir
    await harness.send(".fileinfo", reply_to="400", message_id="501")
    assert "application/pdf" in harness.last()
    await harness.send(".mediainfo", reply_to="400", message_id="502")
    assert "Thumbnail: yes" in harness.last()
    await harness.send(".thumbnail", reply_to="400", message_id="503")
    assert harness.fake.called("send_photo")[0][0][1] == base64.b64decode("aGk=")
    harness.reply_with(message_doc("plain"))
    await harness.send(".fileinfo", reply_to="400", message_id="504")
    assert "no media" in harness.last()


async def test_download_respects_size_limit(harness: Harness) -> None:
    await harness.app.prefs.set("max_upload_mb", 1)
    media_reply(harness, "Video", "huge.mp4", b"x", size=5 * 1024 * 1024)
    await harness.send(".download", reply_to="400")
    assert "larger than" in harness.last()
    assert not harness.fake.called("download")


async def test_sticker_and_profilepic(harness: Harness) -> None:
    fake = harness.fake
    fake.on("get_stickers_by_emoji", {"stickers": [{"sticker_id": "s1", "emoji_character": "😀"}]})
    await harness.send(".sticker 😀")
    assert fake.called("send_message")[0][1]["sticker"] == {"sticker_id": "s1", "emoji_character": "😀"}
    harness.reply_with(
        message_doc(None, sticker={"sticker_id": "s9", "sticker_set_id": "set1", "emoji_character": "🔥"})
    )
    await harness.send(".sticker", reply_to="400", message_id="501")
    assert "set1" in harness.last()
    fake.on("get_stickers_by_emoji", {"stickers": []})
    await harness.send(".sticker 🦄", message_id="502")
    assert "No sticker" in harness.last()
    fake.on("download_profile_picture", lambda guid: b"avatar")
    await harness.send(f".pfp {GROUP}", message_id="503")
    assert fake.called("download_profile_picture")[0][0] == (GROUP,)
    assert fake.called("send_photo")[0][0][1] == b"avatar"


async def test_compress_and_convert_images(harness: Harness) -> None:
    pytest.importorskip("PIL")
    media_reply(harness, "Image", "red.png", png_bytes((3000, 2000)))
    await harness.send(".compress 50", reply_to="400")
    output = harness.fake.called("send_photo")[0][0][1]
    assert output[:2] == b"\xff\xd8"
    from PIL import Image

    assert max(Image.open(io.BytesIO(output)).size) <= 1600
    await harness.send(".convert webp", reply_to="400", message_id="501")
    args, kwargs = harness.fake.called("send_document")[0]
    assert kwargs["file_name"] == "red.webp" and args[1][:4] == b"RIFF"
    await harness.send(".convert exe", reply_to="400", message_id="502")
    assert "Invalid" in harness.last()


async def test_missing_dependencies_degrade(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    import userbot.plugins.media as media

    monkeypatch.setattr(media, "has_pillow", lambda: False)
    monkeypatch.setattr(media, "has_ffmpeg", lambda: False)
    media_reply(harness, "Image", "a.png", b"x")
    await harness.send(".compress", reply_to="400")
    assert "Pillow" in harness.last()
    await harness.send(".convert mp3", reply_to="400", message_id="501")
    assert "ffmpeg" in harness.last()
    await harness.send(".extractaudio", reply_to="400", message_id="502")
    assert "ffmpeg" in harness.last()
    assert not harness.fake.called("download")


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")
async def test_ffmpeg_conversion_real(harness: Harness, tmp_path: object) -> None:
    source = harness.app.settings.cache_dir / "tone.wav"
    process = await asyncio.create_subprocess_exec(
        "ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=1", str(source)
    )
    await process.wait()
    media_reply(harness, "Music", "tone.wav", source.read_bytes())
    await harness.send(".convert mp3", reply_to="400")
    args, kwargs = harness.fake.called("send_document")[0]
    assert kwargs["file_name"] == "tone.mp3" and len(args[1]) > 100
    with pytest.raises(media_tools.MediaToolError):
        await media_tools.ffmpeg_convert(b"not media", ".mp4", "mp3", harness.app.settings.cache_dir)


async def test_gifinfo(harness: Harness) -> None:
    media_reply(harness, "Gif", "a.mp4", b"x", width=320, height=240, time=3)
    await harness.send(".gifinfo", reply_to="400")
    assert "320×240" in harness.last()
    media_reply(harness, "Video", "b.mp4", b"x")
    await harness.send(".gifinfo", reply_to="400", message_id="501")
    assert "Reply to a GIF" in harness.last()
    assert OTHER
