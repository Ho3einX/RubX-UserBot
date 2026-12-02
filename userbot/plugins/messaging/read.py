"""Reading commands: ids, message details, history, search, translation and counters."""

from __future__ import annotations

import re
from typing import Any

from userbot.config.permissions import Level
from userbot.core.command import command
from userbot.core.context import Context, UserError
from userbot.core.formatting import truncate
from userbot.core.helpers import file_info, items, short_guid
from userbot.core.http import ServiceDisabled, ServiceError

CATEGORY = "messaging"
TRANSLATE_URL = "https://api.mymemory.translated.net/get"
_PERSIAN = re.compile(r"[\u0600-\u06FF]")
_LANG = re.compile(r"^[a-z]{2}(-[A-Z]{2})?$")


def _preview(message: Any, width: int = 60) -> str:
    text = message.text if isinstance(message.text, str) else ""
    if not text:
        inline = message.file_inline
        kind = inline.type if inline is not None else message.find_keys("type")
        text = f"[{kind or 'message'}]"
    return truncate(text.replace("\n", " "), width)


@command(
    "id",
    description="Ids of this chat, this message and the replied message",
    description_fa="شناسه‌های این چت، این پیام و پیام ریپلای‌شده",
    category=CATEGORY,
    permission=Level.SUDO,
)
async def id_command(ctx: Context) -> None:
    """Chat, message and author ids."""
    pairs: list[tuple[str, Any]] = [
        (ctx.t("messaging.chat_id"), f"`{ctx.chat_guid}`"),
        (ctx.t("messaging.message_id"), f"`{ctx.message_id}`"),
        (ctx.t("messaging.author_id"), f"`{ctx.author_guid}`"),
    ]
    replied = await ctx.get_reply()
    if replied is not None:
        pairs.append((ctx.t("messaging.reply_id"), f"`{replied.message_id}`"))
        pairs.append((ctx.t("messaging.reply_author"), f"`{replied.author_guid}`"))
    await ctx.respond(ctx.fmt.block("🆔", pairs))


@command(
    "msginfo",
    usage="(reply)",
    description="Details of the replied message",
    description_fa="جزئیات پیام ریپلای‌شده",
    category=CATEGORY,
    requires_reply=True,
)
async def msginfo_command(ctx: Context) -> None:
    """Id, author, type, time, flags and file details."""
    replied = await ctx.require_reply()
    stamp = replied.find_keys("time")
    when = ctx.when(stamp, "%Y-%m-%d %H:%M:%S") if stamp else None
    text = replied.text if isinstance(replied.text, str) else ""
    pairs: list[tuple[str, Any]] = [
        (ctx.t("messaging.message_id"), f"`{replied.message_id}`"),
        (ctx.t("messaging.author_id"), f"`{replied.author_guid}`"),
        (ctx.t("messaging.type"), replied.find_keys("type")),
        (ctx.t("messaging.time"), when),
        (ctx.t("messaging.edited"), ctx.t("common.yes") if replied.is_edited else ctx.t("common.no")),
        (ctx.t("messaging.forwarded_flag"), ctx.t("common.yes") if replied.is_forward else ctx.t("common.no")),
        (ctx.t("messaging.length"), len(text)),
    ]
    info = file_info(replied)
    if info is not None:
        pairs.extend(
            [
                (ctx.t("media.file_name"), info["file_name"]),
                (ctx.t("media.size"), info["size_text"]),
                (ctx.t("media.mime"), info["mime"]),
            ]
        )
    await ctx.respond(ctx.fmt.block(ctx.t("messaging.msginfo_title"), pairs))


@command(
    "history",
    usage="[count]",
    description="Show the latest messages of this chat",
    description_fa="نمایش آخرین پیام‌های این چت",
    category=CATEGORY,
)
async def history_command(ctx: Context) -> None:
    """Latest ``count`` (default 10, max 30) messages before the command."""
    count = ctx.args.int(0, default=10, minimum=1, maximum=30)
    result = await ctx.client.call(ctx.api.get_messages, ctx.chat_guid, ctx.message_id, count + 1, idempotent=True)
    messages = [item for item in items(result, "messages") if str(item.message_id) != ctx.message_id]
    lines = [f"`{item.message_id}` {short_guid(item.author_guid)}: {_preview(item)}" for item in messages[-count:]]
    await ctx.respond(ctx.fmt.section(ctx.t("messaging.history_title", count=len(lines)), lines or ["-"]))


@command(
    "search",
    usage="<text> [--hashtag]",
    description="Search messages in this chat",
    description_fa="جستجوی پیام در این چت",
    category=CATEGORY,
    min_args=1,
)
async def search_command(ctx: Context) -> None:
    """Server-side chat search."""
    query = ctx.args.rest()
    kind = "Hashtag" if ctx.args.flag("hashtag") else "Text"
    result = await ctx.client.call(ctx.api.search_chat_messages, ctx.chat_guid, query, kind, idempotent=True)
    found = items(result, "messages")
    lines = [f"`{item.message_id}` {short_guid(item.author_guid)}: {_preview(item)}" for item in found[:25]]
    await ctx.respond(ctx.fmt.section(ctx.t("messaging.search_title", query=query, count=len(found)), lines or ["-"]))


@command(
    "find",
    usage="<text>",
    description="Search public users, groups and channels",
    description_fa="جستجوی کاربران، گروه‌ها و کانال‌های عمومی",
    category=CATEGORY,
    min_args=1,
)
async def find_command(ctx: Context) -> None:
    """Global object search."""
    query = ctx.args.rest()
    result = await ctx.client.call(ctx.api.search_global_objects, query, idempotent=True)
    objects = items(result, "objects")
    lines = []
    for obj in objects[:25]:
        title = obj.title or f"{obj.first_name or ''} {obj.last_name or ''}".strip() or "-"
        username = f" @{obj.username}" if obj.username else ""
        lines.append(f"{title}{username} — `{obj.object_guid}` ({obj.object_type or obj.type or '-'})")
    await ctx.respond(ctx.fmt.section(ctx.t("messaging.find_title", query=query, count=len(objects)), lines or ["-"]))


async def _text_source(ctx: Context, skip: int) -> str:
    text = ctx.args.text_after(skip)
    if text:
        return text
    replied = await ctx.get_reply()
    if replied is not None and isinstance(replied.text, str):
        return replied.text
    raise UserError("error.usage", usage=ctx.usage())


@command(
    "translate",
    aliases=["tr"],
    usage="<to-lang> [text] [--from=xx] (or reply)",
    description="Translate text with the MyMemory service (external, optional)",
    description_fa="ترجمه متن با سرویس MyMemory (خارجی و اختیاری)",
    category=CATEGORY,
    min_args=1,
)
async def translate_command(ctx: Context) -> None:
    """Translate via an external service; source language guessed from the script unless ``--from`` is given."""
    target = (ctx.args.get(0) or "").lower()
    if not _LANG.match(target):
        raise UserError("error.invalid_value", detail=target)
    text = await _text_source(ctx, 1)
    text = re.sub(r"\s*--from=\S+", "", text).strip()
    source = str(ctx.args.flags.get("from") or ("fa" if _PERSIAN.search(text) else "en"))
    if source == target:
        raise UserError("messaging.same_language")
    try:
        data = await ctx.app.http.get_json(TRANSLATE_URL, {"q": text[:500], "langpair": f"{source}|{target}"})
    except ServiceDisabled as error:
        raise UserError("error.service_disabled") from error
    except ServiceError as error:
        raise UserError("error.service_failed", detail=str(error)) from error
    translated = data.get("responseData", {}).get("translatedText") if isinstance(data, dict) else None
    if not translated:
        raise UserError("error.service_failed", detail="empty")
    await ctx.respond(f"🌐 {source} → {target}\n{translated}")


@command(
    "count",
    usage="[text] (or reply)",
    description="Count characters, words and lines",
    description_fa="شمارش نویسه‌ها، کلمه‌ها و خطوط",
    category=CATEGORY,
)
async def count_command(ctx: Context) -> None:
    """All counters."""
    text = await _text_source(ctx, 0)
    pairs = [
        (ctx.t("messaging.characters"), len(text)),
        (ctx.t("messaging.characters_no_space"), len(re.sub(r"\s", "", text))),
        (ctx.t("messaging.words"), len(text.split())),
        (ctx.t("messaging.lines"), len(text.splitlines()) or 1),
    ]
    await ctx.respond(ctx.fmt.block(ctx.t("messaging.count_title"), pairs))


@command(
    "charcount",
    usage="[text] (or reply)",
    description="Count characters",
    description_fa="شمارش نویسه‌ها",
    category=CATEGORY,
)
async def charcount_command(ctx: Context) -> None:
    """Character count."""
    text = await _text_source(ctx, 0)
    await ctx.respond(ctx.t("messaging.charcount", count=len(text)))


@command(
    "wordcount",
    usage="[text] (or reply)",
    description="Count words",
    description_fa="شمارش کلمه‌ها",
    category=CATEGORY,
)
async def wordcount_command(ctx: Context) -> None:
    """Word count."""
    text = await _text_source(ctx, 0)
    await ctx.respond(ctx.t("messaging.wordcount", count=len(text.split())))
