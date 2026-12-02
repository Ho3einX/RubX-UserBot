"""Media plugin: send, download, inspect and convert files with RubX media APIs."""

from __future__ import annotations

import base64
import time
from pathlib import Path
from typing import Any

from userbot.core.command import command
from userbot.core.context import Context, UserError
from userbot.core.formatting import human_bytes, human_duration
from userbot.core.helpers import download_media, file_info, resolve_local_file, unique_path, write_file
from userbot.core.media_tools import (
    AUDIO_FORMATS,
    IMAGE_FORMATS,
    VIDEO_FORMATS,
    MediaToolError,
    compress_image,
    convert_image,
    ffmpeg_convert,
    has_ffmpeg,
    has_pillow,
    image_info,
)

PLUGIN_NAME = "media"
PLUGIN_VERSION = "1.0.0"
PLUGIN_AUTHOR = "Hossein"
PLUGIN_DESCRIPTION = "Send, download, inspect and convert photos, videos, audio, voice notes and documents"
PLUGIN_DEPENDS = ("system",)

CATEGORY = "media"
SENDERS = {
    "photo": "send_photo",
    "video": "send_video",
    "audio": "send_music",
    "voice": "send_voice",
    "document": "send_document",
}


def _source(ctx: Context, value: str) -> str:
    """An http(s) URL as is, or a path inside the downloads directory."""
    if value.startswith(("http://", "https://")):
        return value
    if "://" in value:
        raise UserError("error.file_not_allowed")
    return str(resolve_local_file(ctx.app, value))


def _progress(ctx: Context) -> Any:
    state = {"last": 0.0}

    async def report(total: int, done: int) -> None:
        now = time.monotonic()
        if not total or now - state["last"] < 3:
            return
        state["last"] = now
        await ctx.respond(ctx.t("media.progress", percent=int(done * 100 / total), size=human_bytes(total)))

    return report


async def _send(ctx: Context, kind: str) -> None:
    value = ctx.args.get(0) or ""
    source = _source(ctx, value)
    caption = ctx.args.text_after(1) or None
    sender = getattr(ctx.api, SENDERS[kind])
    await ctx.client.throttle()
    await ctx.client.call(sender, ctx.chat_guid, source, caption=caption, callback=_progress(ctx))
    await ctx.respond(ctx.t("media.sent", name=Path(value).name or value))


def _sender_command(kind: str, description: str, description_fa: str) -> None:
    @command(
        kind,
        usage="<file in downloads | https URL> [caption]",
        description=description,
        description_fa=description_fa,
        category=CATEGORY,
        min_args=1,
    )
    async def sender(ctx: Context) -> None:
        await _send(ctx, kind)

    sender.__name__ = f"{kind}_command"
    globals()[sender.__name__] = sender


_sender_command("photo", "Send a photo", "ارسال عکس")
_sender_command("video", "Send a video", "ارسال ویدیو")
_sender_command("audio", "Send a music file", "ارسال فایل صوتی")
_sender_command("voice", "Send a voice note", "ارسال پیام صوتی")
_sender_command("document", "Send a file as a document", "ارسال فایل به صورت سند")


@command(
    "upload",
    usage="<file in downloads> [caption]",
    description="Upload a file from the downloads folder as a document",
    description_fa="آپلود فایل از پوشه دانلودها به صورت سند",
    category=CATEGORY,
    min_args=1,
)
async def upload_command(ctx: Context) -> None:
    """Local files only; URLs go through the kind-specific commands."""
    if (ctx.args.get(0) or "").startswith(("http://", "https://")):
        raise UserError("error.file_not_allowed")
    await _send(ctx, "document")


@command(
    "download",
    aliases=["dl"],
    usage="(reply to media)",
    description="Download the replied media into the downloads folder",
    description_fa="دانلود رسانه ریپلای‌شده در پوشه دانلودها",
    category=CATEGORY,
    requires_reply=True,
)
async def download_command(ctx: Context) -> None:
    """Save with a sanitised, unique name."""
    replied = await ctx.require_reply()
    data, info = await download_media(ctx, replied)
    name = str(info.get("file_name") or f"file-{replied.message_id}")
    path = unique_path(ctx.app.settings.downloads_dir, name)
    await write_file(path, data)
    await ctx.respond(ctx.t("media.downloaded", name=path.name, size=human_bytes(len(data))))


def _info_pairs(ctx: Context, info: dict[str, Any], detailed: bool) -> list[tuple[str, Any]]:
    pairs: list[tuple[str, Any]] = [
        (ctx.t("media.file_name"), info["file_name"]),
        (ctx.t("messaging.type"), info["type"]),
        (ctx.t("media.size"), info["size_text"]),
        (ctx.t("media.mime"), info["mime"]),
    ]
    if detailed:
        dims = f"{info['width']}×{info['height']}" if info.get("width") and info.get("height") else None
        duration = human_duration(float(info["duration"])) if info.get("duration") else None
        pairs.extend(
            [
                (ctx.t("media.dimensions"), dims),
                (ctx.t("media.duration"), duration),
                (ctx.t("media.thumbnail"), ctx.t("common.yes") if info["has_thumbnail"] else ctx.t("common.no")),
                ("dc", info["dc_id"]),
            ]
        )
    return pairs


async def _replied_info(ctx: Context) -> tuple[Any, dict[str, Any]]:
    replied = await ctx.require_reply()
    info = file_info(replied)
    if info is None:
        raise UserError("error.no_media")
    return replied, info


@command(
    "fileinfo",
    usage="(reply)",
    description="Name, type, size and MIME type of the replied file",
    description_fa="نام، نوع، حجم و MIME فایل ریپلای‌شده",
    category=CATEGORY,
    requires_reply=True,
)
async def fileinfo_command(ctx: Context) -> None:
    """Basic file facts."""
    _, info = await _replied_info(ctx)
    await ctx.respond(ctx.fmt.block(ctx.t("media.info_title"), _info_pairs(ctx, info, False)))


@command(
    "mediainfo",
    usage="(reply)",
    description="Detailed media information: dimensions, duration, thumbnail",
    description_fa="اطلاعات کامل رسانه: ابعاد، مدت، پیش‌نمایش",
    category=CATEGORY,
    requires_reply=True,
)
async def mediainfo_command(ctx: Context) -> None:
    """File facts plus dimensions and duration reported by Rubika."""
    _, info = await _replied_info(ctx)
    await ctx.respond(ctx.fmt.block(ctx.t("media.info_title"), _info_pairs(ctx, info, True)))


@command(
    "gifinfo",
    usage="(reply to a GIF)",
    description="Information about the replied GIF (frames need Pillow)",
    description_fa="اطلاعات GIF ریپلای‌شده (تعداد فریم با Pillow)",
    category=CATEGORY,
    requires_reply=True,
)
async def gifinfo_command(ctx: Context) -> None:
    """Rubika metadata; frame data when the file is a real GIF and Pillow is installed."""
    replied, info = await _replied_info(ctx)
    if info["type"] != "Gif" and not str(info.get("file_name") or "").lower().endswith(".gif"):
        raise UserError("media.not_gif")
    pairs = _info_pairs(ctx, info, True)
    if has_pillow() and str(info.get("mime") or "").endswith("gif"):
        data, _ = await download_media(ctx, replied, progress=False)
        try:
            details = await image_info(data)
            pairs.append((ctx.t("media.frames"), details["frames"]))
        except MediaToolError:
            pass
    await ctx.respond(ctx.fmt.block(ctx.t("media.info_title"), pairs))


@command(
    "thumbnail",
    aliases=["thumb"],
    usage="(reply)",
    description="Send the thumbnail embedded in the replied media",
    description_fa="ارسال پیش‌نمایش داخل رسانه ریپلای‌شده",
    category=CATEGORY,
    requires_reply=True,
)
async def thumbnail_command(ctx: Context) -> None:
    """Decode ``file_inline.thumb_inline`` and send it as a photo."""
    replied, _ = await _replied_info(ctx)
    encoded = replied.file_inline.find_keys("thumb_inline")
    if not isinstance(encoded, str) or not encoded:
        raise UserError("media.no_thumbnail")
    try:
        data = base64.b64decode(encoded)
    except ValueError as error:
        raise UserError("media.no_thumbnail") from error
    await ctx.client.throttle()
    await ctx.client.call(ctx.api.send_photo, ctx.chat_guid, data, reply_to_message_id=str(replied.message_id))


@command(
    "sticker",
    usage="<emoji> | (reply to a sticker)",
    description="Send a sticker for an emoji, or show information about the replied sticker",
    description_fa="ارسال استیکر برای یک ایموجی یا اطلاعات استیکر ریپلای‌شده",
    category=CATEGORY,
)
async def sticker_command(ctx: Context) -> None:
    """``get_stickers_by_emoji`` then ``send_message(sticker=...)``."""
    emoji = ctx.args.get(0)
    if not emoji:
        replied = await ctx.require_reply()
        sticker = replied.sticker
        if sticker is None:
            raise UserError("media.not_sticker")
        pairs = [
            ("emoji", sticker.emoji_character),
            ("sticker_id", sticker.sticker_id),
            ("set", sticker.sticker_set_id),
        ]
        await ctx.respond(ctx.fmt.block(ctx.t("media.sticker_title"), pairs))
        return
    result = await ctx.client.call(ctx.api.get_stickers_by_emoji, emoji, idempotent=True)
    stickers = result.find_keys("stickers") if result is not None else None
    if not isinstance(stickers, list) or not stickers:
        raise UserError("media.no_sticker", emoji=emoji)
    choice = stickers[ctx.args.int(1, default=1, minimum=1, maximum=len(stickers)) - 1]
    await ctx.client.throttle()
    await ctx.client.call(ctx.api.send_message, ctx.chat_guid, sticker=choice.to_dict)


@command(
    "profilepic",
    aliases=["pfp"],
    usage="[user|group|channel] (or reply)",
    description="Send the current profile picture of a user, group or channel",
    description_fa="ارسال عکس پروفایل فعلی کاربر، گروه یا کانال",
    category=CATEGORY,
)
async def profilepic_command(ctx: Context) -> None:
    """``download_profile_picture`` then ``send_photo``."""
    value = ctx.args.get(0)
    guid = value if value and value[:2] in ("g0", "c0") else await ctx.resolve_user(value) or ctx.chat_guid
    data = await ctx.client.call(ctx.api.download_profile_picture, guid, idempotent=True)
    if not data:
        raise UserError("account.no_avatar")
    await ctx.client.throttle()
    await ctx.client.call(ctx.api.send_photo, ctx.chat_guid, bytes(data), reply_to_message_id=ctx.message_id)


@command(
    "compress",
    usage="[quality 10-95] (reply to a photo)",
    description="Re-encode the replied photo smaller (needs Pillow)",
    description_fa="فشرده‌سازی عکس ریپلای‌شده (نیاز به Pillow)",
    category=CATEGORY,
    requires_reply=True,
)
async def compress_command(ctx: Context) -> None:
    """JPEG re-encode with a size bound."""
    if not has_pillow():
        raise UserError("error.missing_dependency", name="Pillow")
    quality = ctx.args.int(0, default=70, minimum=10, maximum=95)
    replied = await ctx.require_reply()
    data, _ = await download_media(ctx, replied)
    try:
        output = await compress_image(data, quality)
    except MediaToolError as error:
        raise UserError("error.invalid_value", detail=str(error)) from error
    await ctx.client.throttle()
    caption = ctx.t("media.compressed", before=human_bytes(len(data)), after=human_bytes(len(output)))
    await ctx.client.call(ctx.api.send_photo, ctx.chat_guid, output, caption=caption)


@command(
    "convert",
    usage="<png|jpg|webp|bmp|gif|mp3|ogg|wav|m4a|flac|mp4|mkv|webm|mov> (reply)",
    description="Convert the replied image (Pillow) or audio/video (ffmpeg) to another format",
    description_fa="تبدیل قالب عکس (Pillow) یا صدا/ویدیو (ffmpeg) ریپلای‌شده",
    category=CATEGORY,
    requires_reply=True,
    min_args=1,
)
async def convert_command(ctx: Context) -> None:
    """Images via Pillow, audio and video via ffmpeg; the result is sent as a document."""
    target = (ctx.args.get(0) or "").lower().lstrip(".")
    replied = await ctx.require_reply()
    if target in IMAGE_FORMATS:
        if not has_pillow():
            raise UserError("error.missing_dependency", name="Pillow")
    elif target in AUDIO_FORMATS or target in VIDEO_FORMATS:
        if not has_ffmpeg():
            raise UserError("error.missing_dependency", name="ffmpeg")
    else:
        raise UserError("error.invalid_value", detail=target)
    data, info = await download_media(ctx, replied)
    try:
        if target in IMAGE_FORMATS:
            output = await convert_image(data, target)
        else:
            suffix = Path(str(info.get("file_name") or "")).suffix
            output = await ffmpeg_convert(data, suffix, target, ctx.app.settings.cache_dir)
    except MediaToolError as error:
        raise UserError("error.invalid_value", detail=str(error)) from error
    name = f"{Path(str(info.get('file_name') or 'file')).stem}.{target}"
    await ctx.client.throttle()
    await ctx.client.call(ctx.api.send_document, ctx.chat_guid, output, file_name=name)


@command(
    "extractaudio",
    usage="(reply to a video)",
    description="Extract the audio track of the replied video as MP3 (needs ffmpeg)",
    description_fa="استخراج صدای ویدیوی ریپلای‌شده به MP3 (نیاز به ffmpeg)",
    category=CATEGORY,
    requires_reply=True,
)
async def extractaudio_command(ctx: Context) -> None:
    """ffmpeg ``-vn`` to MP3, sent as music."""
    if not has_ffmpeg():
        raise UserError("error.missing_dependency", name="ffmpeg")
    replied = await ctx.require_reply()
    data, info = await download_media(ctx, replied)
    suffix = Path(str(info.get("file_name") or "video.mp4")).suffix
    try:
        output = await ffmpeg_convert(data, suffix, "mp3", ctx.app.settings.cache_dir, audio_only=True)
    except MediaToolError as error:
        raise UserError("error.invalid_value", detail=str(error)) from error
    name = f"{Path(str(info.get('file_name') or 'audio')).stem}.mp3"
    await ctx.client.throttle()
    await ctx.client.call(ctx.api.send_music, ctx.chat_guid, output, file_name=name)
