"""Member actions, warnings, locks, lockdown, anti-abuse switches, purge and clean."""

from __future__ import annotations

from userbot.core.command import command
from userbot.core.context import Context, UserError
from userbot.core.formatting import human_duration, parse_duration
from userbot.core.helpers import display_name, ensure_right, items
from userbot.core.modtools import (
    admin_guids,
    apply_warning,
    ban,
    delete,
    get_settings,
    kick,
    save_settings,
    soft_mute,
    unban,
)
from userbot.database.models import LOCK_TYPES

CATEGORY = "groups"
GROUP = ["group"]
MAX_PURGE = 200
DELETE_BATCH = 50
SEND_MESSAGES = "SendMessages"


async def _member_target(ctx: Context) -> str:
    """Target member from the first argument or the reply; refuses self and admins."""
    guid = await ctx.require_user()
    if guid == ctx.app.client.guid:
        raise UserError("account.self")
    if guid in await admin_guids(ctx.app, ctx.chat_guid):
        raise UserError("groups.target_admin")
    return guid


def _reason(ctx: Context) -> str:
    """Reason text: everything after the user argument, or all arguments when replying."""
    if ctx.reply_message_id and not (ctx.args.get(0) or "").startswith(("u0", "@")):
        return ctx.args.rest()[:200]
    return ctx.args.rest(1)[:200]


def _actor(ctx: Context) -> str:
    return ctx.author_guid


@command(
    "mute",
    usage="<user> [duration e.g. 10m, 1h] (or reply)",
    description="Soft-mute a member: their new messages are deleted (needs delete rights)",
    description_fa="سکوت نرم: پیام‌های جدید عضو حذف می‌شود (نیاز به دسترسی حذف)",
    category=CATEGORY,
    chat_types=GROUP,
)
async def mute_command(ctx: Context) -> None:
    """Rubika has no per-member restriction API for user accounts; this mute deletes new messages."""
    await ensure_right(ctx, "DeleteGlobalAllMessages")
    guid = await _member_target(ctx)
    raw = ctx.args.get(0 if ctx.reply_message_id and not (ctx.args.get(0) or "").startswith(("u0", "@")) else 1)
    seconds = None
    if raw:
        try:
            seconds = parse_duration(raw)
        except ValueError as error:
            raise UserError("error.invalid_value", detail=str(error)) from error
    await soft_mute(ctx.app, ctx.chat_guid, guid, seconds, "manual", _actor(ctx))
    name = await display_name(ctx.app, guid)
    length = human_duration(seconds) if seconds else ctx.t("groups.forever")
    await ctx.respond(ctx.t("groups.muted_user", name=name, duration=length))


@command(
    "unmute",
    usage="<user> (or reply)",
    description="Lift a soft mute",
    description_fa="برداشتن سکوت عضو",
    category=CATEGORY,
    chat_types=GROUP,
)
async def unmute_command(ctx: Context) -> None:
    """Remove the member from the muted list."""
    guid = await ctx.require_user()
    removed = await ctx.app.repos.groups.list_remove(ctx.chat_guid, guid, "muted")
    if removed:
        await ctx.app.repos.groups.log(ctx.chat_guid, "unmute", guid, "", _actor(ctx))
    await ctx.respond(
        ctx.t("groups.unmuted_user", name=await display_name(ctx.app, guid)) if removed else ctx.t("error.not_found")
    )


@command(
    "kick",
    usage="<user> [reason] (or reply)",
    description="Remove a member from this group (asks for confirmation)",
    description_fa="اخراج عضو از گروه (با تایید)",
    category=CATEGORY,
    chat_types=GROUP,
)
async def kick_command(ctx: Context) -> None:
    """Ban then unban, after confirmation."""
    await ensure_right(ctx, "BanMember")
    guid = await _member_target(ctx)
    name = await display_name(ctx.app, guid)
    reason = _reason(ctx)

    async def run() -> str:
        await kick(ctx.app, ctx.chat_guid, guid, reason, _actor(ctx))
        return ctx.t("groups.kicked", name=name)

    await ctx.confirm(ctx.t("groups.kick_review", name=name), run)


@command(
    "ban",
    usage="<user> [reason] (or reply)",
    description="Ban a member from this group (asks for confirmation)",
    description_fa="مسدود کردن عضو در گروه (با تایید)",
    category=CATEGORY,
    chat_types=GROUP,
)
async def ban_command(ctx: Context) -> None:
    """Ban after confirmation."""
    await ensure_right(ctx, "BanMember")
    guid = await _member_target(ctx)
    name = await display_name(ctx.app, guid)
    reason = _reason(ctx)

    async def run() -> str:
        await ban(ctx.app, ctx.chat_guid, guid, reason, _actor(ctx))
        return ctx.t("groups.banned", name=name)

    await ctx.confirm(ctx.t("groups.ban_review", name=name), run)


@command(
    "unban",
    usage="<user> (or reply)",
    description="Lift a ban",
    description_fa="رفع مسدودیت عضو",
    category=CATEGORY,
    chat_types=GROUP,
)
async def unban_command(ctx: Context) -> None:
    """Unban."""
    await ensure_right(ctx, "BanMember")
    guid = await ctx.require_user()
    await unban(ctx.app, ctx.chat_guid, guid, _actor(ctx))
    await ctx.respond(ctx.t("groups.unbanned", name=await display_name(ctx.app, guid)))


@command(
    "warn",
    usage="<user> [reason] (or reply)",
    description="Warn a member; the group's warn action applies at the limit",
    description_fa="اخطار به عضو؛ در رسیدن به سقف، اقدام تعیین‌شده اجرا می‌شود",
    category=CATEGORY,
    chat_types=GROUP,
)
async def warn_command(ctx: Context) -> None:
    """Persistent warning with escalation."""
    settings = await get_settings(ctx.app, ctx.chat_guid)
    right = "BanMember" if settings.warn_action in ("ban", "kick") else "DeleteGlobalAllMessages"
    await ensure_right(ctx, right)
    guid = await _member_target(ctx)
    count, limit, action = await apply_warning(ctx.app, ctx.chat_guid, guid, _reason(ctx), _actor(ctx))
    name = await display_name(ctx.app, guid)
    if action:
        await ctx.respond(ctx.t("groups.warn_limit", name=name, limit=limit, action=ctx.t(f"groups.action_{action}")))
    else:
        await ctx.respond(ctx.t("groups.warned", name=name, count=count, limit=limit))


@command(
    "unwarn",
    usage="<user> (or reply)",
    description="Remove the newest warning of a member",
    description_fa="حذف آخرین اخطار عضو",
    category=CATEGORY,
    chat_types=GROUP,
)
async def unwarn_command(ctx: Context) -> None:
    """Drop one warning."""
    guid = await ctx.require_user()
    removed = await ctx.app.repos.groups.remove_last_warning(ctx.chat_guid, guid)
    count = await ctx.app.repos.groups.warning_count(ctx.chat_guid, guid)
    await ctx.respond(ctx.t("groups.unwarned", count=count) if removed else ctx.t("error.not_found"))


@command(
    "warnings",
    usage="[user] (or reply)",
    description="Warnings of a member",
    description_fa="اخطارهای یک عضو",
    category=CATEGORY,
    chat_types=GROUP,
)
async def warnings_command(ctx: Context) -> None:
    """List warnings with reasons."""
    guid = await ctx.require_user()
    warnings = await ctx.app.repos.groups.warnings(ctx.chat_guid, guid)
    settings = await get_settings(ctx.app, ctx.chat_guid)
    lines = [f"{ctx.when(item.created_at)} — {item.reason or '-'}" for item in warnings]
    title = ctx.t(
        "groups.warnings_title", name=await display_name(ctx.app, guid), count=len(warnings), limit=settings.warn_limit
    )
    await ctx.respond(ctx.fmt.section(title, lines or ["-"]))


@command(
    "clearwarnings",
    usage="<user> (or reply)",
    description="Remove every warning of a member",
    description_fa="حذف همه اخطارهای عضو",
    category=CATEGORY,
    chat_types=GROUP,
)
async def clearwarnings_command(ctx: Context) -> None:
    """Reset warnings."""
    guid = await ctx.require_user()
    removed = await ctx.app.repos.groups.clear_warnings(ctx.chat_guid, guid)
    await ctx.respond(ctx.t("groups.warnings_cleared", count=removed))


async def _set_lock(ctx: Context, locked: bool) -> None:
    kind = (ctx.args.get(0) or "").lower()
    if kind not in LOCK_TYPES:
        await ctx.respond(ctx.t("groups.lock_types", types=", ".join(LOCK_TYPES)))
        return
    await ensure_right(ctx, "DeleteGlobalAllMessages")
    settings = await get_settings(ctx.app, ctx.chat_guid)
    locks = set(settings.locks)
    if locked:
        locks.add(kind)
        settings.mod_enabled = True
    else:
        locks.discard(kind)
    settings.locks = sorted(locks)
    await save_settings(ctx.app, ctx.chat_guid, settings)
    await ctx.app.repos.groups.log(ctx.chat_guid, "lock" if locked else "unlock", None, kind, _actor(ctx))
    await ctx.respond(ctx.t("groups.locked" if locked else "groups.unlocked", kind=kind))


@command(
    "lock",
    usage=f"<{'|'.join(LOCK_TYPES)}>",
    description="Delete a kind of content from non-admins (enables moderation)",
    description_fa="حذف یک نوع محتوا از غیرادمین‌ها (مدیریت خودکار فعال می‌شود)",
    category=CATEGORY,
    chat_types=GROUP,
)
async def lock_command(ctx: Context) -> None:
    """Add a content lock."""
    await _set_lock(ctx, True)


@command(
    "unlock",
    usage=f"<{'|'.join(LOCK_TYPES)}>",
    description="Remove a content lock",
    description_fa="برداشتن قفل یک نوع محتوا",
    category=CATEGORY,
    chat_types=GROUP,
)
async def unlock_command(ctx: Context) -> None:
    """Remove a content lock."""
    await _set_lock(ctx, False)


@command(
    "lockdown",
    description="Stop members from sending messages (asks for confirmation)",
    description_fa="بستن ارسال پیام برای اعضا (با تایید)",
    category=CATEGORY,
    chat_types=GROUP,
)
async def lockdown_command(ctx: Context) -> None:
    """Remove ``SendMessages`` from the default member rights, remembering the previous rights."""
    await ensure_right(ctx, "SetMemberAccess")
    current = await ctx.client.call(ctx.api.get_group_default_access, ctx.chat_guid, idempotent=True)
    access = current.find_keys("access_list") if current is not None else None
    rights = [str(item) for item in access] if isinstance(access, list) else []

    async def run() -> str:
        settings = await get_settings(ctx.app, ctx.chat_guid)
        settings.saved_default_access = rights
        await save_settings(ctx.app, ctx.chat_guid, settings)
        await ctx.client.call(
            ctx.api.set_group_default_access, ctx.chat_guid, [r for r in rights if r != SEND_MESSAGES]
        )
        await ctx.app.repos.groups.log(ctx.chat_guid, "lockdown", None, "", _actor(ctx))
        return ctx.t("groups.lockdown_on")

    await ctx.confirm(ctx.t("groups.lockdown_review"), run)


@command(
    "unlockall",
    description="End a lockdown and remove every content lock",
    description_fa="پایان قفل کامل و برداشتن همه قفل‌ها",
    category=CATEGORY,
    chat_types=GROUP,
)
async def unlockall_command(ctx: Context) -> None:
    """Restore member rights saved by lockdown (or add SendMessages) and clear content locks."""
    await ensure_right(ctx, "SetMemberAccess")
    settings = await get_settings(ctx.app, ctx.chat_guid)
    rights = list(settings.saved_default_access)
    if not rights:
        current = await ctx.client.call(ctx.api.get_group_default_access, ctx.chat_guid, idempotent=True)
        access = current.find_keys("access_list") if current is not None else None
        rights = [str(item) for item in access] if isinstance(access, list) else []
    if SEND_MESSAGES not in rights:
        rights.append(SEND_MESSAGES)
    await ctx.client.call(ctx.api.set_group_default_access, ctx.chat_guid, rights)
    settings.saved_default_access = []
    settings.locks = []
    await save_settings(ctx.app, ctx.chat_guid, settings)
    await ctx.app.repos.groups.log(ctx.chat_guid, "unlockall", None, "", _actor(ctx))
    await ctx.respond(ctx.t("groups.unlockall_done"))


def _switch(name: str, attr: str, description: str, description_fa: str) -> None:
    @command(
        name,
        usage="[on|off]",
        description=description,
        description_fa=description_fa,
        category=CATEGORY,
        chat_types=GROUP,
    )
    async def toggle(ctx: Context) -> None:
        settings = await get_settings(ctx.app, ctx.chat_guid)
        choice = (ctx.args.get(0) or "").lower()
        if choice not in ("on", "off"):
            state = ctx.t("common.on") if getattr(settings, attr) else ctx.t("common.off")
            await ctx.respond(ctx.t("groups.switch_show", name=name, state=state))
            return
        if choice == "on":
            await ensure_right(ctx, "DeleteGlobalAllMessages")
            settings.mod_enabled = True
        setattr(settings, attr, choice == "on")
        await save_settings(ctx.app, ctx.chat_guid, settings)
        state = ctx.t("common.on") if choice == "on" else ctx.t("common.off")
        await ctx.respond(ctx.t("groups.switch_set", name=name, state=state))

    toggle.__name__ = f"{name}_command"
    globals()[toggle.__name__] = toggle


_switch("antispam", "antispam", "Delete repeated identical messages", "حذف پیام‌های تکراری")
_switch("antiflood", "antiflood", "Act on members who send too many messages", "برخورد با ارسال پیام‌های پشت‌سرهم")
_switch("antiforward", "antiforward", "Delete forwarded messages from non-admins", "حذف پیام‌های فورواردی غیرادمین‌ها")
_switch("antilink", "antilink", "Delete links from non-admins", "حذف لینک‌های غیرادمین‌ها")
_switch("antibot", "antibot", "Delete messages of bot accounts", "حذف پیام‌های حساب‌های ربات")


async def _delete_in_batches(ctx: Context, ids: list[str]) -> int:
    deleted = 0
    for start in range(0, len(ids), DELETE_BATCH):
        batch = ids[start : start + DELETE_BATCH]
        if await delete(ctx.app, ctx.chat_guid, batch):
            deleted += len(batch)
    return deleted


def _as_int(value: object) -> int:
    try:
        return int(str(value))
    except ValueError:
        return 0


@command(
    "purge",
    usage="(reply to the first message to delete)",
    description="Delete every message from the replied one up to this command (max 200, confirmed)",
    description_fa="حذف همه پیام‌ها از پیام ریپلای‌شده تا این دستور (حداکثر ۲۰۰، با تایید)",
    category=CATEGORY,
    requires_reply=True,
)
async def purge_command(ctx: Context) -> None:
    """Range delete after confirmation."""
    if ctx.chat_type != "private":
        await ensure_right(ctx, "DeleteGlobalAllMessages")
    first = _as_int(ctx.reply_message_id)
    result = await ctx.client.call(ctx.api.get_messages, ctx.chat_guid, ctx.message_id, MAX_PURGE, idempotent=True)
    ids = sorted(
        {str(item.message_id) for item in items(result, "messages") if _as_int(item.message_id) >= first},
        key=_as_int,
    )
    if ctx.message_id not in ids:
        ids.append(ctx.message_id)

    async def run() -> str | None:
        count = await _delete_in_batches(ctx, ids)
        await ctx.app.repos.groups.log(ctx.chat_guid, "purge", None, str(count), _actor(ctx))
        await ctx.client.send_text(ctx.chat_guid, ctx.t("groups.purged", count=count))
        return None

    await ctx.confirm(ctx.t("groups.purge_review", count=len(ids)), run)


@command(
    "clean",
    usage="[count]",
    description="Delete your own latest messages in this chat (max 100, confirmed)",
    description_fa="حذف آخرین پیام‌های خودتان در این چت (حداکثر ۱۰۰، با تایید)",
    category=CATEGORY,
)
async def clean_command(ctx: Context) -> None:
    """Delete the account's own recent messages."""
    count = ctx.args.int(0, default=10, minimum=1, maximum=100)
    me = ctx.app.client.guid
    result = await ctx.client.call(ctx.api.get_messages, ctx.chat_guid, ctx.message_id, 100, idempotent=True)
    own = [str(item.message_id) for item in items(result, "messages") if item.author_guid == me]
    own = [item for item in own if item != ctx.message_id]
    targets = [*sorted(own, key=_as_int)[-count:], ctx.message_id]

    async def run() -> str | None:
        await _delete_in_batches(ctx, targets)
        return None

    await ctx.confirm(ctx.t("groups.clean_review", count=len(targets) - 1), run)
