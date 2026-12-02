"""Sending, editing, deleting, forwarding, pinning, reactions and formatting helpers."""

from __future__ import annotations

from rubx import utils
from rubx.enums import ReactionType

from userbot.core.command import command
from userbot.core.context import Context, UserError
from userbot.core.helpers import display_name, ensure_right

CATEGORY = "messaging"

REACTION_ALIASES = {
    "❤️": ReactionType.RED_HEART,
    "❤": ReactionType.RED_HEART,
    "👍": ReactionType.THUMBS_UP,
    "👎": ReactionType.THUMBS_DOWN,
    "🔥": ReactionType.FIRE,
    "👏": ReactionType.CLAPPING_HANDS,
    "😁": ReactionType.BEAMING_FACE,
    "🤔": ReactionType.THINKING_FACE,
    "🎉": ReactionType.PARTY_POPPER,
    "🙏": ReactionType.FOLDED_HANDS,
    "👌": ReactionType.OKAY,
    "😍": ReactionType.SMILING_FACE_WITH_HEART_EYES,
    "💯": ReactionType.HUNDRED_POINTS,
    "😂": ReactionType.ROLLING_ON_THE_FLOOR_LAUGHING,
    "⚡": ReactionType.HIGH_VOLTAGE,
    "🏆": ReactionType.TROPHY,
    "💔": ReactionType.BROKEN_HEART,
    "👀": ReactionType.EYES,
    "🤝": ReactionType.HANDSHAKE,
    "😎": ReactionType.SMILING_FACE_WITH_SUNGLASSES,
}


def parse_reaction(value: str) -> int:
    """Reaction id from an emoji, a ``ReactionType`` name or a number.

    Raises:
        UserError: Unknown reaction.
    """
    text = value.strip()
    if text in REACTION_ALIASES:
        return int(REACTION_ALIASES[text])
    if text.isdigit() and int(text) in {int(item) for item in ReactionType}:
        return int(text)
    try:
        return int(ReactionType[text.upper()])
    except KeyError:
        raise UserError("messaging.unknown_reaction", value=text) from None


async def resolve_chat(ctx: Context, value: str) -> str:
    """Chat guid from ``me``, a guid or a ``@username``."""
    text = value.strip()
    if text in ("me", "saved", "cloud"):
        guid = ctx.app.client.guid
        if not guid:
            raise UserError("error.not_found")
        return guid
    if text[:2] in ("u0", "g0", "c0", "b0", "s0") and len(text) > 10:
        return text
    result = await ctx.client.call(ctx.api.get_object_by_username, text.lstrip("@"), idempotent=True)
    guid = result.find_keys(("object_guid", "user_guid", "group_guid", "channel_guid")) if result else None
    if not isinstance(guid, str) or not guid:
        raise UserError("error.user_not_found", user=text)
    return guid


async def delete_trigger(ctx: Context) -> None:
    """Remove the owner's command message (used when the command produced a new message)."""
    if ctx.message.is_me:
        await ctx.client.call(ctx.api.delete_messages, ctx.chat_guid, [ctx.message_id])


@command(
    "say",
    usage="<text>",
    description="Send a message to this chat (Markdown supported)",
    description_fa="ارسال پیام در همین چت (با پشتیبانی Markdown)",
    category=CATEGORY,
    min_args=1,
)
async def say_command(ctx: Context) -> None:
    """Send ``text`` as a new message and remove the command."""
    await ctx.client.send_text(ctx.chat_guid, ctx.args.text_after(0))
    await delete_trigger(ctx)


@command(
    "reply",
    usage="<text> (reply)",
    description="Reply to the replied message with a text",
    description_fa="پاسخ دادن به پیام ریپلای‌شده",
    category=CATEGORY,
    requires_reply=True,
    min_args=1,
)
async def reply_command(ctx: Context) -> None:
    """Quote the replied message."""
    await ctx.client.send_text(ctx.chat_guid, ctx.args.text_after(0), reply_to=ctx.reply_message_id)
    await delete_trigger(ctx)


@command(
    "edit",
    usage="<new text> (reply to your message)",
    description="Edit one of your own messages",
    description_fa="ویرایش یکی از پیام‌های خودتان",
    category=CATEGORY,
    requires_reply=True,
    min_args=1,
)
async def edit_command(ctx: Context) -> None:
    """Edit the replied message when the account wrote it."""
    replied = await ctx.require_reply()
    if replied.author_guid != ctx.app.client.guid:
        raise UserError("messaging.not_own")
    await ctx.client.edit_text(ctx.chat_guid, str(replied.message_id), ctx.args.text_after(0))
    await delete_trigger(ctx)


@command(
    "delete",
    aliases=["del"],
    usage="(reply) [--local]",
    description="Delete the replied message (for everyone, or only for you with --local)",
    description_fa="حذف پیام ریپلای‌شده (برای همه یا با --local فقط برای خودتان)",
    category=CATEGORY,
    requires_reply=True,
)
async def delete_command(ctx: Context) -> None:
    """Delete the replied message and the command."""
    replied = await ctx.require_reply()
    if replied.author_guid != ctx.app.client.guid and ctx.chat_type != "private" and not ctx.args.flag("local"):
        await ensure_right(ctx, "DeleteGlobalAllMessages")
    kind = "Local" if ctx.args.flag("local") else "Global"
    await ctx.client.call(ctx.api.delete_messages, ctx.chat_guid, [str(replied.message_id)], type=kind)
    await delete_trigger(ctx)


@command(
    "forward",
    aliases=["fwd"],
    usage="<chat|@username|me> (reply)",
    description="Forward the replied message to another chat",
    description_fa="فوروارد پیام ریپلای‌شده به چت دیگر",
    category=CATEGORY,
    requires_reply=True,
    min_args=1,
)
async def forward_command(ctx: Context) -> None:
    """Forward one message."""
    target = await resolve_chat(ctx, ctx.args.get(0) or "")
    await ctx.client.call(ctx.api.forward_messages, ctx.chat_guid, target, [str(ctx.reply_message_id)])
    await ctx.respond(ctx.t("messaging.forwarded"))


@command(
    "copy",
    usage="<chat|@username|me> (reply)",
    description="Copy the replied message to another chat without the forward header",
    description_fa="کپی پیام ریپلای‌شده بدون برچسب فوروارد",
    category=CATEGORY,
    requires_reply=True,
    min_args=1,
)
async def copy_command(ctx: Context) -> None:
    """Re-send the replied message with RubX's ``Update.copy``."""
    target = await resolve_chat(ctx, ctx.args.get(0) or "")
    replied = await ctx.require_reply()
    await ctx.client.throttle()
    await replied.copy(target, from_object_guid=ctx.chat_guid, message_ids=[str(replied.message_id)])
    await ctx.respond(ctx.t("messaging.copied"))


@command(
    "save",
    usage="(reply)",
    description="Save the replied message to Saved Messages",
    description_fa="ذخیره پیام ریپلای‌شده در پیام‌های ذخیره‌شده",
    category=CATEGORY,
    requires_reply=True,
)
async def save_command(ctx: Context) -> None:
    """Forward to the account's own chat."""
    me = ctx.app.client.guid or ""
    await ctx.client.call(ctx.api.forward_messages, ctx.chat_guid, me, [str(ctx.reply_message_id)])
    await ctx.respond(ctx.t("messaging.saved"))


async def _pin(ctx: Context, action: str) -> None:
    if ctx.chat_type != "private":
        await ensure_right(ctx, "PinMessages")
    await ctx.client.call(ctx.api.set_pin_message, ctx.chat_guid, str(ctx.reply_message_id), action)


@command(
    "pin",
    usage="(reply)",
    description="Pin the replied message",
    description_fa="سنجاق کردن پیام ریپلای‌شده",
    category=CATEGORY,
    requires_reply=True,
)
async def pin_command(ctx: Context) -> None:
    """Pin (checks the PinMessages right in groups and channels)."""
    await _pin(ctx, "Pin")
    await ctx.respond(ctx.t("messaging.pinned"))


@command(
    "unpin",
    usage="(reply)",
    description="Unpin the replied message",
    description_fa="برداشتن سنجاق پیام ریپلای‌شده",
    category=CATEGORY,
    requires_reply=True,
)
async def unpin_command(ctx: Context) -> None:
    """Unpin."""
    await _pin(ctx, "Unpin")
    await ctx.respond(ctx.t("messaging.unpinned"))


@command(
    "react",
    usage="<emoji|name|id> (reply) | list",
    description="Add a reaction to the replied message",
    description_fa="افزودن واکنش به پیام ریپلای‌شده",
    category=CATEGORY,
    min_args=1,
)
async def react_command(ctx: Context) -> None:
    """React, or list the supported emoji shortcuts."""
    if ctx.args.get(0) == "list":
        await ctx.respond(" ".join(REACTION_ALIASES) + "\n" + ctx.t("messaging.react_hint"))
        return
    if not ctx.reply_message_id:
        raise UserError("error.reply_required")
    reaction = parse_reaction(ctx.args.get(0) or "")
    await ctx.client.call(ctx.api.add_reaction, ctx.chat_guid, str(ctx.reply_message_id), reaction)
    await delete_trigger(ctx)


@command(
    "unreact",
    usage="<emoji|name|id> (reply)",
    description="Remove your reaction from the replied message",
    description_fa="حذف واکنش شما از پیام ریپلای‌شده",
    category=CATEGORY,
    requires_reply=True,
    min_args=1,
)
async def unreact_command(ctx: Context) -> None:
    """Remove a reaction."""
    reaction = parse_reaction(ctx.args.get(0) or "")
    await ctx.client.call(ctx.api.remove_reaction, ctx.chat_guid, str(ctx.reply_message_id), reaction)
    await delete_trigger(ctx)


async def _send_formatted(ctx: Context, text: str, parse_mode: str | None = None) -> None:
    await ctx.client.send_text(ctx.chat_guid, text, reply_to=ctx.reply_message_id, parse_mode=parse_mode)
    await delete_trigger(ctx)


@command(
    "markdown",
    aliases=["md"],
    usage="<markdown text>",
    description="Send Markdown-formatted text",
    description_fa="ارسال متن با قالب Markdown",
    category=CATEGORY,
    min_args=1,
)
async def markdown_command(ctx: Context) -> None:
    """Send with Markdown parsing."""
    await _send_formatted(ctx, ctx.args.text_after(0), "markdown")


@command(
    "html",
    usage="<html text>",
    description="Send HTML-formatted text",
    description_fa="ارسال متن با قالب HTML",
    category=CATEGORY,
    min_args=1,
)
async def html_command(ctx: Context) -> None:
    """Send with HTML parsing (RubX converts it to Markdown)."""
    await _send_formatted(ctx, ctx.args.text_after(0), "html")


def _wrapper(name: str, func_name: str, description: str, description_fa: str) -> None:
    builder = getattr(utils, func_name)

    @command(
        name, usage="<text>", description=description, description_fa=description_fa, category=CATEGORY, min_args=1
    )
    async def formatter(ctx: Context) -> None:
        await _send_formatted(ctx, builder(ctx.args.text_after(0)))

    formatter.__name__ = f"{name}_command"
    globals()[formatter.__name__] = formatter


_wrapper("bold", "bold", "Send bold text", "ارسال متن پررنگ")
_wrapper("italic", "italic", "Send italic text", "ارسال متن کج")
_wrapper("code", "code", "Send monospace text", "ارسال متن تک‌فاصله")
_wrapper("spoiler", "spoiler", "Send spoiler text", "ارسال متن مخفی (اسپویلر)")


@command(
    "quote",
    usage="<text>",
    description="Send text as a quote block",
    description_fa="ارسال متن به شکل نقل‌قول",
    category=CATEGORY,
    min_args=1,
)
async def quote_command(ctx: Context) -> None:
    """Every line prefixed with ``> ``."""
    lines = ctx.args.text_after(0).splitlines() or [""]
    await _send_formatted(ctx, "\n".join(f"> {line}" for line in lines))


@command(
    "link",
    usage="<url> <text>",
    description="Send a hyperlink",
    description_fa="ارسال لینک با متن دلخواه",
    category=CATEGORY,
    min_args=2,
)
async def link_command(ctx: Context) -> None:
    """``[text](url)`` with an http(s) URL only."""
    url = ctx.args.get(0) or ""
    if not url.startswith(("http://", "https://")):
        raise UserError("error.invalid_value", detail=url)
    await _send_formatted(ctx, utils.hyperlink(ctx.args.text_after(1), url))


@command(
    "mention",
    usage="<user|@username> [text]",
    description="Mention a user by guid with custom text",
    description_fa="منشن کردن کاربر با متن دلخواه",
    category=CATEGORY,
)
async def mention_command(ctx: Context) -> None:
    """``[text](guid)`` mention."""
    guid = await ctx.resolve_user(ctx.args.get(0))
    if guid is None:
        raise UserError("error.usage", usage=ctx.usage())
    text = ctx.args.text_after(1) if ctx.args.get(0) else ""
    label = text or await display_name(ctx.app, guid)
    await _send_formatted(ctx, utils.mention(label, guid))
