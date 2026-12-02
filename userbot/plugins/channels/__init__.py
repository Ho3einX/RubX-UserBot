"""Channels plugin: channel information, posting, history, search, pins and settings."""

from __future__ import annotations

from typing import Any

from userbot.core.command import command
from userbot.core.context import Context, UserError
from userbot.core.formatting import truncate
from userbot.core.helpers import ensure_right, items, short_guid

PLUGIN_NAME = "channels"
PLUGIN_VERSION = "1.0.0"
PLUGIN_AUTHOR = "Hossein"
PLUGIN_DESCRIPTION = "Channel information, posting, history, search, pins and settings"
PLUGIN_DEPENDS = ("system",)

CATEGORY = "channels"
CHANNEL_TYPES = {"public": "Public", "private": "Private"}


async def channel_target(ctx: Context, index: int = 0) -> str:
    """Channel guid from an argument (``c0...`` or ``@username``) or the current channel."""
    value = ctx.args.get(index)
    if value and value.startswith("c0"):
        return value
    if value and value.startswith("@"):
        result = await ctx.client.call(ctx.api.get_object_by_username, value.lstrip("@"), idempotent=True)
        guid = result.find_keys("channel_guid") if result is not None else None
        if isinstance(guid, str) and guid:
            return guid
        raise UserError("channels.not_channel")
    if ctx.chat_type == "channel":
        return ctx.chat_guid
    raise UserError("channels.not_channel")


def _explicit(ctx: Context) -> int:
    """Number of leading arguments that named a channel."""
    value = ctx.args.get(0) or ""
    return 1 if value.startswith(("c0", "@")) else 0


def _preview(message: Any) -> str:
    text = message.text if isinstance(message.text, str) else ""
    return truncate(text.replace("\n", " "), 70) if text else "[media]"


@command(
    "channelinfo",
    aliases=["cinfo"],
    usage="[channel]",
    description="Information about a channel",
    description_fa="اطلاعات کانال",
    category=CATEGORY,
)
async def channelinfo_command(ctx: Context) -> None:
    """Title, username, members and description."""
    guid = await channel_target(ctx)
    result = await ctx.client.call(ctx.api.get_channel_info, guid, idempotent=True)
    pairs = [
        (ctx.t("groups.title"), result.find_keys(("channel_title", "title"))),
        (ctx.t("account.guid"), f"`{guid}`"),
        (ctx.t("account.username"), result.find_keys("username")),
        (ctx.t("account.members"), result.find_keys("count_members")),
        (ctx.t("account.description"), result.find_keys("description")),
        (ctx.t("channels.type"), result.find_keys("channel_type")),
    ]
    await ctx.respond(ctx.fmt.block(ctx.t("channels.info_title"), pairs))


@command(
    "channelstats",
    aliases=["cstats"],
    usage="[channel]",
    description="Member count and recent post activity of a channel (from the data Rubika returns)",
    description_fa="تعداد اعضا و فعالیت اخیر کانال (بر اساس داده روبیکا)",
    category=CATEGORY,
)
async def channelstats_command(ctx: Context) -> None:
    """Counts only; Rubika exposes no channel analytics API to user accounts."""
    guid = await channel_target(ctx)
    info = await ctx.client.call(ctx.api.get_channel_info, guid, idempotent=True)
    last_id = info.find_keys("last_message_id")
    posts: list[Any] = []
    if last_id:
        history = await ctx.client.call(ctx.api.get_messages, guid, last_id, 50, idempotent=True)
        posts = items(history, "messages")
    times = [float(item.time) for item in posts if item.time]
    span_days = (max(times) - min(times)) / 86400 if len(times) > 1 else 0.0
    views = [int(item.count_seen) for item in posts if item.count_seen]
    pairs = [
        (ctx.t("account.members"), info.find_keys("count_members")),
        (ctx.t("channels.recent_posts"), len(posts)),
        (ctx.t("channels.per_day"), f"{len(posts) / span_days:.1f}" if span_days >= 1 else "-"),
        (ctx.t("channels.avg_views"), f"{sum(views) / len(views):.0f}" if views else "-"),
    ]
    await ctx.respond(ctx.fmt.block(ctx.t("channels.stats_title"), pairs))


@command(
    "createchannel",
    usage='"<title>" [description]',
    description="Create a channel (no members are added)",
    description_fa="ساخت کانال (بدون افزودن عضو)",
    category=CATEGORY,
    min_args=1,
)
async def createchannel_command(ctx: Context) -> None:
    """``add_channel`` with a title and optional description."""
    title = ctx.args.get(0) or ""
    if not 1 <= len(title) <= 64:
        raise UserError("account.too_long")
    description = ctx.args.rest(1) or None
    result = await ctx.client.call(ctx.api.add_channel, title, description)
    await ctx.respond(ctx.t("channels.created", title=title, guid=result.find_keys("channel_guid") or "-"))


@command(
    "channeladmins",
    usage="[channel]",
    description="Admins of a channel",
    description_fa="ادمین‌های کانال",
    category=CATEGORY,
)
async def channeladmins_command(ctx: Context) -> None:
    """Admin list."""
    guid = await channel_target(ctx)
    result = await ctx.client.call(ctx.api.get_channel_admin_members, guid, idempotent=True)
    members = items(result, "in_chat_members")
    lines = [f"{m.first_name or ''} {m.last_name or ''}".strip() + f" — `{m.member_guid}`" for m in members]
    await ctx.respond(ctx.fmt.section(ctx.t("groups.admins_title", count=len(members)), lines or ["-"]))


@command(
    "channelmembers",
    usage="[channel] [search]",
    description="List or search channel members (admins only)",
    description_fa="فهرست یا جستجوی اعضای کانال (فقط ادمین)",
    category=CATEGORY,
)
async def channelmembers_command(ctx: Context) -> None:
    """First page of members."""
    guid = await channel_target(ctx)
    query = ctx.args.rest(_explicit(ctx)) or None
    result = await ctx.client.call(ctx.api.get_channel_all_members, guid, query, idempotent=True)
    members = items(result, "in_chat_members")
    lines = [f"{m.first_name or ''} {m.last_name or ''}".strip() + f" — `{m.member_guid}`" for m in members[:40]]
    await ctx.respond(ctx.fmt.section(ctx.t("groups.members_title", count=len(members)), lines or ["-"]))


@command(
    "channelinvite",
    usage="[channel] [new]",
    description="Invite link of a channel; 'new' revokes it and creates another (confirmed)",
    description_fa="لینک دعوت کانال؛ new لینک جدید می‌سازد (با تایید)",
    category=CATEGORY,
)
async def channelinvite_command(ctx: Context) -> None:
    """Show or renew the invite link."""
    guid = await channel_target(ctx)
    if (ctx.args.get(_explicit(ctx)) or "") == "new":

        async def renew() -> str:
            result = await ctx.client.call(ctx.api.set_channel_link, guid)
            return ctx.t("groups.link", link=result.find_keys("join_link") or "-")

        await ctx.confirm(ctx.t("groups.link_review"), renew)
        return
    result = await ctx.client.call(ctx.api.get_channel_link, guid, idempotent=True)
    await ctx.respond(ctx.t("groups.link", link=result.find_keys("join_link") or "-"))


@command(
    "channelpost",
    aliases=["cpost"],
    usage="<channel> <text>",
    description="Publish a post in a channel you administer",
    description_fa="انتشار پست در کانالی که ادمین آن هستید",
    category=CATEGORY,
    min_args=2,
)
async def channelpost_command(ctx: Context) -> None:
    """Send one post."""
    guid = await channel_target(ctx)
    text = ctx.args.text_after(1)
    result = await ctx.client.send_text(guid, text)
    await ctx.respond(ctx.t("channels.posted", id=result.message_id or "-"))


@command(
    "channelpostreply",
    aliases=["creply"],
    usage="<channel> <post id> <text>",
    description="Publish a post replying to an earlier post",
    description_fa="انتشار پست در پاسخ به پست قبلی",
    category=CATEGORY,
    min_args=3,
)
async def channelpostreply_command(ctx: Context) -> None:
    """Send a reply post."""
    guid = await channel_target(ctx)
    post_id = str(ctx.args.int(1, minimum=1))
    result = await ctx.client.send_text(guid, ctx.args.text_after(2), reply_to=post_id)
    await ctx.respond(ctx.t("channels.posted", id=result.message_id or "-"))


@command(
    "channelhistory",
    aliases=["chistory"],
    usage="[channel] [count]",
    description="Latest posts of a channel",
    description_fa="آخرین پست‌های کانال",
    category=CATEGORY,
)
async def channelhistory_command(ctx: Context) -> None:
    """Up to 30 latest posts."""
    guid = await channel_target(ctx)
    count = ctx.args.int(_explicit(ctx), default=10, minimum=1, maximum=30)
    info = await ctx.client.call(ctx.api.get_channel_info, guid, idempotent=True)
    last_id = info.find_keys("last_message_id")
    if not last_id:
        await ctx.respond("-")
        return
    result = await ctx.client.call(ctx.api.get_messages, guid, last_id, count, idempotent=True)
    posts = items(result, "messages")
    lines = [f"`{post.message_id}` {_preview(post)}" for post in posts[-count:]]
    await ctx.respond(ctx.fmt.section(ctx.t("messaging.history_title", count=len(lines)), lines or ["-"]))


@command(
    "channelsearch",
    aliases=["csearch"],
    usage="<channel> <text>",
    description="Search posts of a channel",
    description_fa="جستجو در پست‌های کانال",
    category=CATEGORY,
    min_args=2,
)
async def channelsearch_command(ctx: Context) -> None:
    """Server-side search."""
    guid = await channel_target(ctx)
    query = ctx.args.rest(1)
    result = await ctx.client.call(ctx.api.search_chat_messages, guid, query, idempotent=True)
    found = items(result, "messages")
    lines = [f"`{post.message_id}` {_preview(post)}" for post in found[:25]]
    await ctx.respond(ctx.fmt.section(ctx.t("messaging.search_title", query=query, count=len(found)), lines or ["-"]))


async def _pin(ctx: Context, action: str) -> str:
    guid = await channel_target(ctx)
    explicit = _explicit(ctx)
    post_id = ctx.args.get(explicit) or ctx.reply_message_id
    if not post_id:
        raise UserError("error.usage", usage=ctx.usage())
    if guid == ctx.chat_guid:
        await ensure_right(ctx, "PinMessages")
    await ctx.client.call(ctx.api.set_pin_message, guid, str(post_id), action)
    return str(post_id)


@command(
    "channelpin",
    usage="[channel] <post id> (or reply)",
    description="Pin a channel post",
    description_fa="سنجاق کردن پست کانال",
    category=CATEGORY,
)
async def channelpin_command(ctx: Context) -> None:
    """Pin."""
    await _pin(ctx, "Pin")
    await ctx.respond(ctx.t("messaging.pinned"))


@command(
    "channelunpin",
    usage="[channel] <post id> (or reply)",
    description="Unpin a channel post",
    description_fa="برداشتن سنجاق پست کانال",
    category=CATEGORY,
)
async def channelunpin_command(ctx: Context) -> None:
    """Unpin."""
    await _pin(ctx, "Unpin")
    await ctx.respond(ctx.t("messaging.unpinned"))


@command(
    "channelforward",
    aliases=["cforward"],
    usage="<channel> (reply)",
    description="Forward the replied message to a channel",
    description_fa="فوروارد پیام ریپلای‌شده به کانال",
    category=CATEGORY,
    requires_reply=True,
    min_args=1,
)
async def channelforward_command(ctx: Context) -> None:
    """Forward one message into a channel."""
    guid = await channel_target(ctx)
    await ctx.client.call(ctx.api.forward_messages, ctx.chat_guid, guid, [str(ctx.reply_message_id)])
    await ctx.respond(ctx.t("messaging.forwarded"))


@command(
    "channelsettings",
    aliases=["csettings"],
    usage="[channel] <title|description|sign|type|history> <value>",
    description="Change channel title, description, signatures, type or history visibility",
    description_fa="تغییر عنوان، توضیحات، امضا، نوع یا نمایش تاریخچه کانال",
    category=CATEGORY,
    min_args=2,
)
async def channelsettings_command(ctx: Context) -> None:
    """``edit_channel_info`` with one validated field."""
    guid = await channel_target(ctx)
    start = _explicit(ctx)
    key = (ctx.args.get(start) or "").lower()
    value = ctx.args.rest(start + 1)
    if not value:
        raise UserError("error.usage", usage=ctx.usage())
    fields: dict[str, Any]
    if key == "title":
        fields = {"title": value[:64]}
    elif key == "description":
        fields = {"description": value[:255]}
    elif key == "sign":
        if value.lower() not in ("on", "off"):
            raise UserError("error.invalid_value", detail=value)
        fields = {"sign_messages": value.lower() == "on"}
    elif key == "type":
        if value.lower() not in CHANNEL_TYPES:
            raise UserError("error.invalid_value", detail=value)
        fields = {"channel_type": CHANNEL_TYPES[value.lower()]}
    elif key == "history":
        if value.lower() not in ("visible", "hidden"):
            raise UserError("error.invalid_value", detail=value)
        fields = {"chat_history_for_new_members": value.capitalize()}
    else:
        raise UserError("error.usage", usage=ctx.usage())
    await ctx.client.call(ctx.api.edit_channel_info, guid, **fields)
    await ctx.respond(ctx.t("channels.settings_set", name=key, guid=short_guid(guid)))
