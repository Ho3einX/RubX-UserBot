"""Account plugin: profile, contacts, blocking, sessions and chat list."""

from __future__ import annotations

from typing import Any

from userbot.config.permissions import Level
from userbot.core.command import command
from userbot.core.context import Context, UserError
from userbot.core.helpers import display_name, download_media, items, short_guid

PLUGIN_NAME = "account"
PLUGIN_VERSION = "1.0.0"
PLUGIN_AUTHOR = "Hossein"
PLUGIN_DESCRIPTION = "Profile, contacts, blocking, sessions and chat list of the logged-in account"
PLUGIN_DEPENDS = ("system",)

CATEGORY = "account"
PRIVACY_CHOICES = {"everybody": "Everybody", "contacts": "MyContacts", "nobody": "Nobody"}


def _value(result: Any, key: str) -> Any:
    value = result.find_keys(key) if result is not None else None
    if value is None or value == "":
        return None
    return value


def _when(ctx: Context, value: Any) -> str | None:
    try:
        stamp = float(value)
    except (TypeError, ValueError):
        return None
    if stamp <= 0:
        return None
    return ctx.when(stamp)


def _profile_pairs(ctx: Context, result: Any) -> list[tuple[str, Any]]:
    first = _value(result, "first_name") or ""
    last = _value(result, "last_name") or ""
    username = _value(result, "username")
    return [
        (ctx.t("account.name"), f"{first} {last}".strip() or None),
        (ctx.t("account.username"), f"@{username}" if username else None),
        (ctx.t("account.guid"), f"`{_value(result, 'user_guid')}`"),
        (ctx.t("account.bio"), _value(result, "bio")),
        (ctx.t("account.last_online"), _when(ctx, _value(result, "last_online"))),
        (ctx.t("account.verified"), ctx.t("common.yes") if _value(result, "is_verified") else None),
    ]


@command(
    "me",
    description="Profile of the logged-in account",
    description_fa="پروفایل حساب متصل",
    category=CATEGORY,
)
async def me_command(ctx: Context) -> None:
    """Own profile (phone number not shown)."""
    result = await ctx.client.call(ctx.api.get_me, idempotent=True)
    await ctx.respond(ctx.fmt.block(ctx.t("account.me_title"), _profile_pairs(ctx, result)))


@command(
    "profile",
    aliases=["whois"],
    usage="[user|@username] (or reply)",
    description="Profile of a user, group or channel",
    description_fa="پروفایل کاربر، گروه یا کانال",
    category=CATEGORY,
)
async def profile_command(ctx: Context) -> None:
    """User profile from an argument, the reply, or the current chat."""
    target = ctx.args.get(0)
    if target and target[:2] in ("g0", "c0"):
        guid = target
    else:
        guid = await ctx.resolve_user(target) or ctx.chat_guid
    result = await ctx.client.call(ctx.api.get_info, guid, idempotent=True)
    if result is None:
        raise UserError("error.not_found")
    if guid.startswith(("g0", "c0")):
        pairs = [
            (ctx.t("account.title"), _value(result, "title")),
            (ctx.t("account.guid"), f"`{guid}`"),
            (ctx.t("account.members"), _value(result, "count_members")),
            (ctx.t("account.description"), _value(result, "description")),
            (ctx.t("account.username"), _value(result, "username")),
        ]
    else:
        pairs = _profile_pairs(ctx, result)
    await ctx.respond(ctx.fmt.block(ctx.t("account.profile_title"), pairs))


@command(
    "myid",
    description="Guid of the logged-in account",
    description_fa="شناسه حساب متصل",
    category=CATEGORY,
)
async def myid_command(ctx: Context) -> None:
    """Own guid."""
    await ctx.respond(ctx.t("account.myid", guid=ctx.app.client.guid))


@command(
    "username",
    usage="[new_username] | check <username>",
    description="Show, check or change the account username",
    description_fa="نمایش، بررسی یا تغییر نام کاربری",
    category=CATEGORY,
)
async def username_command(ctx: Context) -> None:
    """Username management."""
    first = ctx.args.get(0)
    if first is None:
        result = await ctx.client.call(ctx.api.get_me, idempotent=True)
        username = _value(result, "username")
        await ctx.respond(ctx.t("account.username_show", username=f"@{username}" if username else "-"))
        return
    if first == "check":
        name = (ctx.args.get(1) or "").lstrip("@")
        if not name:
            raise UserError("error.usage", usage=ctx.usage())
        result = await ctx.client.call(ctx.api.check_user_username, name, idempotent=True)
        exists = _value(result, "exist")
        key = "account.username_taken" if exists else "account.username_free"
        await ctx.respond(ctx.t(key, username=name))
        return
    name = first.lstrip("@")
    if not (5 <= len(name) <= 32) or not name.replace("_", "").isalnum() or not name.isascii():
        raise UserError("account.username_invalid")
    await ctx.client.call(ctx.api.update_username, name)
    await ctx.respond(ctx.t("account.username_set", username=name))


@command(
    "name",
    usage='<first name> ["last name"]',
    description="Change the account first and last name",
    description_fa="تغییر نام و نام خانوادگی حساب",
    category=CATEGORY,
    min_args=1,
)
async def name_command(ctx: Context) -> None:
    """Update the profile name."""
    first = ctx.args.get(0) or ""
    last = ctx.args.rest(1)
    if len(first) > 64 or len(last) > 64:
        raise UserError("account.too_long")
    await ctx.client.call(ctx.api.update_profile, first_name=first, last_name=last)
    await ctx.respond(ctx.t("account.name_set", name=f"{first} {last}".strip()))


@command(
    "bio",
    usage="<text>",
    description="Change the account bio",
    description_fa="تغییر بیوگرافی حساب",
    category=CATEGORY,
    min_args=1,
)
async def bio_command(ctx: Context) -> None:
    """Update the bio."""
    text = ctx.args.text_after(0)
    if len(text) > 200:
        raise UserError("account.too_long")
    await ctx.client.call(ctx.api.update_profile, bio=text)
    await ctx.respond(ctx.t("account.bio_set"))


@command(
    "avatar",
    usage="[user] (or reply)",
    description="Show the profile pictures count and the current picture",
    description_fa="نمایش تعداد و تصویر فعلی پروفایل",
    category=CATEGORY,
)
async def avatar_command(ctx: Context) -> None:
    """Count avatars and send the current one."""
    guid = await ctx.resolve_user(ctx.args.get(0)) or ctx.app.client.guid or ""
    avatars = await ctx.client.call(ctx.api.get_avatars, guid, idempotent=True)
    count = len(items(avatars, "avatars"))
    if not count:
        await ctx.respond(ctx.t("account.no_avatar"))
        return
    data = await ctx.client.call(ctx.api.download_profile_picture, guid, idempotent=True)
    caption = ctx.t("account.avatar_count", count=count, name=await display_name(ctx.app, guid))
    if data:
        await ctx.client.throttle()
        await ctx.client.call(
            ctx.api.send_photo, ctx.chat_guid, bytes(data), caption=caption, reply_to_message_id=ctx.message_id
        )
        return
    await ctx.respond(caption)


@command(
    "setavatar",
    usage="(reply to a photo)",
    description="Set the replied photo as the account profile picture",
    description_fa="تنظیم عکس ریپلای‌شده به عنوان عکس پروفایل",
    category=CATEGORY,
    requires_reply=True,
)
async def setavatar_command(ctx: Context) -> None:
    """Download the photo and upload it as avatar."""
    replied = await ctx.require_reply()
    if not replied.photo:
        raise UserError("account.photo_required")
    data, _ = await download_media(ctx, replied)
    await ctx.client.call(ctx.api.upload_avatar, "me", data, file_name="avatar.jpg")
    await ctx.respond(ctx.t("account.avatar_set"))


@command(
    "contacts",
    usage="[search]",
    description="List contacts (phone numbers are not shown)",
    description_fa="فهرست مخاطبان (بدون نمایش شماره)",
    category=CATEGORY,
)
async def contacts_command(ctx: Context) -> None:
    """First page of contacts, optionally filtered by name."""
    result = await ctx.client.call(ctx.api.get_contacts, idempotent=True)
    users = items(result, "users")
    query = ctx.args.rest().lower()
    lines = []
    for user in users:
        name = f"{user.first_name or ''} {user.last_name or ''}".strip() or "-"
        if query and query not in name.lower():
            continue
        lines.append(f"{name} — `{user.user_guid}`")
    total = len(lines)
    await ctx.respond(ctx.fmt.section(ctx.t("account.contacts_title", count=total), lines[:40] or ["-"]))


@command(
    "blocked",
    description="List blocked users",
    description_fa="فهرست کاربران مسدود",
    category=CATEGORY,
)
async def blocked_command(ctx: Context) -> None:
    """Blocked users."""
    result = await ctx.client.call(ctx.api.get_blocked_users, idempotent=True)
    users = items(result, "abs_users") or items(result, "users")
    lines = [
        f"{user.first_name or ''} {user.last_name or ''}".strip() + f" — `{user.object_guid or user.user_guid}`"
        for user in users
    ]
    await ctx.respond(ctx.fmt.section(ctx.t("account.blocked_title", count=len(lines)), lines[:40] or ["-"]))


@command(
    "block",
    usage="[user] (or reply / private chat)",
    description="Block a user",
    description_fa="مسدود کردن کاربر",
    category=CATEGORY,
)
async def block_command(ctx: Context) -> None:
    """Block the given user, the replied author, or the private chat partner."""
    guid = await _target_or_private(ctx)
    await ctx.client.call(ctx.api.block_user, guid)
    await ctx.respond(ctx.t("account.blocked", user=short_guid(guid)))


@command(
    "unblock",
    usage="[user] (or reply / private chat)",
    description="Unblock a user",
    description_fa="رفع مسدودیت کاربر",
    category=CATEGORY,
)
async def unblock_command(ctx: Context) -> None:
    """Unblock a user."""
    guid = await _target_or_private(ctx)
    await ctx.client.call(ctx.api.unblock_user, guid)
    await ctx.respond(ctx.t("account.unblocked", user=short_guid(guid)))


async def _target_or_private(ctx: Context) -> str:
    guid = await ctx.resolve_user(ctx.args.get(0))
    if guid is None and ctx.chat_type == "private" and ctx.chat_guid != ctx.app.client.guid:
        guid = ctx.chat_guid
    if guid is None:
        raise UserError("error.usage", usage=ctx.usage())
    if guid == ctx.app.client.guid:
        raise UserError("account.self")
    return guid


@command(
    "sessions",
    usage="[kill <number> | kill others]",
    description="List active sessions, or terminate one after confirmation",
    description_fa="فهرست نشست‌های فعال یا پایان دادن به یکی پس از تایید",
    category=CATEGORY,
)
async def sessions_command(ctx: Context) -> None:
    """Session list with numbers; ``kill`` asks for confirmation."""
    result = await ctx.client.call(ctx.api.get_my_sessions, idempotent=True)
    sessions = items(result, "sessions")
    if ctx.args.get(0) == "kill":
        target = ctx.args.get(1) or ""
        if target == "others":

            async def kill_others() -> str:
                await ctx.client.call(ctx.api.terminate_other_sessions)
                return ctx.t("account.sessions_killed_all")

            await ctx.confirm(ctx.t("account.sessions_kill_all_review"), kill_others)
            return
        index = ctx.args.int(1, minimum=1, maximum=max(1, len(sessions)))
        if index > len(sessions):
            raise UserError("error.not_found")
        session = sessions[index - 1]
        key = str(session.key or session.session_key or "")
        if not key:
            raise UserError("error.not_found")
        label = f"{session.device_model or '-'} / {session.app_name or '-'}"

        async def kill() -> str:
            await ctx.client.call(ctx.api.terminate_session, key)
            return ctx.t("account.session_killed", session=label)

        await ctx.confirm(ctx.t("account.session_kill_review", session=label), kill)
        return
    lines = []
    for number, session in enumerate(sessions, start=1):
        active = _when(ctx, session.last_activity) or "-"
        lines.append(
            f"{number}. {session.device_model or '-'} • {session.app_name or '-'} {session.app_version or ''} "
            f"• {session.country or ''} • {active}"
        )
    await ctx.respond(ctx.fmt.section(ctx.t("account.sessions_title", count=len(lines)), lines or ["-"]))


@command(
    "accountinfo",
    description="Account summary: profile, two-step status and privacy",
    description_fa="خلاصه حساب: پروفایل، تایید دومرحله‌ای و حریم خصوصی",
    category=CATEGORY,
)
async def accountinfo_command(ctx: Context) -> None:
    """Profile plus security and privacy settings."""
    me = await ctx.client.call(ctx.api.get_me, idempotent=True)
    two_step = await ctx.client.call(ctx.api.get_two_passcode_status, idempotent=True)
    privacy = await ctx.client.call(ctx.api.get_privacy_setting, idempotent=True)
    pairs = _profile_pairs(ctx, me)
    has_password = _value(two_step, "has_password")
    pairs.append((ctx.t("account.two_step"), ctx.t("common.yes") if has_password else ctx.t("common.no")))
    for key in ("show_my_last_online", "show_my_phone_number", "show_my_profile_photo", "can_join_chat_by"):
        pairs.append((key, _value(privacy, key)))
    await ctx.respond(ctx.fmt.block(ctx.t("account.info_title"), pairs))


@command(
    "chatlist",
    aliases=["dialogs"],
    usage="[unread]",
    description="Recent chats with unread counts",
    description_fa="چت‌های اخیر با تعداد پیام‌های خوانده‌نشده",
    category=CATEGORY,
)
async def chatlist_command(ctx: Context) -> None:
    """First page of the chat list."""
    result = await ctx.client.call(ctx.api.get_chats, idempotent=True)
    chats = items(result, "chats")
    only_unread = ctx.args.get(0) == "unread"
    lines = []
    for chat in chats:
        unread = int(chat.count_unseen or 0)
        if only_unread and not unread:
            continue
        obj = chat.abs_object
        title = (obj.title or f"{obj.first_name or ''} {obj.last_name or ''}".strip()) if obj is not None else ""
        badge = f" ({unread})" if unread else ""
        lines.append(f"{title or '-'}{badge} — `{chat.object_guid}`")
    await ctx.respond(ctx.fmt.section(ctx.t("account.chats_title", count=len(lines)), lines[:40] or ["-"]))


@command(
    "online",
    description="Number of online members of the current group",
    description_fa="تعداد اعضای آنلاین گروه فعلی",
    category=CATEGORY,
    chat_types=["group"],
    permission=Level.SUDO,
)
async def online_command(ctx: Context) -> None:
    """Online member count (RubX has no presence API for setting your own status)."""
    result = await ctx.client.call(ctx.api.get_group_online_count, ctx.chat_guid, idempotent=True)
    await ctx.respond(ctx.t("account.online", count=_value(result, "online_count") or 0))


@command(
    "lastseen",
    usage="[user] | set <everybody|contacts|nobody>",
    description="Last seen time of a user, or who may see yours",
    description_fa="آخرین بازدید کاربر یا تنظیم نمایش آخرین بازدید شما",
    category=CATEGORY,
)
async def lastseen_command(ctx: Context) -> None:
    """Read another user's last seen time or change the own privacy setting."""
    if ctx.args.get(0) == "set":
        choice = PRIVACY_CHOICES.get((ctx.args.get(1) or "").lower())
        if choice is None:
            raise UserError("error.usage", usage=ctx.usage())
        await ctx.client.call(ctx.api.set_setting, show_my_last_online=choice)
        await ctx.respond(ctx.t("account.lastseen_set", value=choice))
        return
    guid = await ctx.resolve_user(ctx.args.get(0))
    if guid is None and ctx.chat_type == "private":
        guid = ctx.chat_guid
    if guid is None:
        raise UserError("error.usage", usage=ctx.usage())
    result = await ctx.client.call(ctx.api.get_user_info, guid, idempotent=True)
    seen = _when(ctx, _value(result, "last_online"))
    status = _value(result, "online_time")
    text = seen or (str(status.type if hasattr(status, "type") else status) if status else ctx.t("account.hidden"))
    await ctx.respond(ctx.t("account.lastseen", user=await display_name(ctx.app, guid), value=text))
