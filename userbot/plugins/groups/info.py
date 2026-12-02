"""Group information, invite links, joining and leaving, and group settings."""

from __future__ import annotations

from typing import Any

from rubx import utils

from userbot.config.permissions import Level
from userbot.core.command import command
from userbot.core.context import Context, UserError
from userbot.core.helpers import display_name, download_media, ensure_right, items
from userbot.core.modtools import admin_guids, get_settings, save_settings

CATEGORY = "groups"
GROUP = ["group"]
MAX_NEW_GROUP_MEMBERS = 5
SLOW_MODE_VALUES = (0, 10, 30, 60, 300, 900, 3600)


def _member_line(member: Any) -> str:
    name = f"{member.first_name or ''} {member.last_name or ''}".strip() or "-"
    role = f" [{member.join_type}]" if member.join_type and member.join_type != "Member" else ""
    return f"{name}{role} — `{member.member_guid}`"


@command(
    "groupinfo",
    aliases=["ginfo"],
    description="Information about this group",
    description_fa="اطلاعات این گروه",
    category=CATEGORY,
    chat_types=GROUP,
)
async def groupinfo_command(ctx: Context) -> None:
    """Title, members, description and slow mode."""
    result = await ctx.client.call(ctx.api.get_group_info, ctx.chat_guid, idempotent=True)
    pairs = [
        (ctx.t("groups.title"), result.find_keys(("group_title", "title"))),
        (ctx.t("account.guid"), f"`{ctx.chat_guid}`"),
        (ctx.t("account.members"), result.find_keys("count_members")),
        (ctx.t("account.description"), result.find_keys("description")),
        (ctx.t("groups.slow_mode"), result.find_keys("slow_mode")),
    ]
    await ctx.respond(ctx.fmt.block(ctx.t("groups.info_title"), pairs))


@command(
    "members",
    usage="[search]",
    description="List or search group members",
    description_fa="فهرست یا جستجوی اعضای گروه",
    category=CATEGORY,
    chat_types=GROUP,
)
async def members_command(ctx: Context) -> None:
    """First page of members."""
    query = ctx.args.rest() or None
    result = await ctx.client.call(ctx.api.get_group_all_members, ctx.chat_guid, query, idempotent=True)
    members = items(result, "in_chat_members")
    lines = [_member_line(member) for member in members[:40]]
    await ctx.respond(ctx.fmt.section(ctx.t("groups.members_title", count=len(members)), lines or ["-"]))


@command(
    "memberinfo",
    usage="[user] (or reply)",
    description="Profile, admin status, warnings and mute state of a member",
    description_fa="پروفایل، وضعیت ادمین، اخطارها و سکوت یک عضو",
    category=CATEGORY,
    chat_types=GROUP,
)
async def memberinfo_command(ctx: Context) -> None:
    """Member summary."""
    guid = await ctx.require_user()
    repo = ctx.app.repos.groups
    admins = await admin_guids(ctx.app, ctx.chat_guid)
    yes, no = ctx.t("common.yes"), ctx.t("common.no")
    pairs = [
        (ctx.t("account.name"), await display_name(ctx.app, guid)),
        (ctx.t("account.guid"), f"`{guid}`"),
        (ctx.t("groups.is_admin"), yes if guid in admins else no),
        (ctx.t("groups.warnings"), await repo.warning_count(ctx.chat_guid, guid)),
        (ctx.t("groups.muted"), yes if await repo.in_list(ctx.chat_guid, guid, "muted") else no),
        (ctx.t("groups.whitelisted"), yes if await repo.in_list(ctx.chat_guid, guid, "whitelist") else no),
    ]
    await ctx.respond(ctx.fmt.block(ctx.t("groups.member_title"), pairs))


@command(
    "admins",
    description="List the admins of this group",
    description_fa="فهرست ادمین‌های گروه",
    category=CATEGORY,
    chat_types=GROUP,
)
async def admins_command(ctx: Context) -> None:
    """Admin names."""
    result = await ctx.client.call(ctx.api.get_group_admin_members, ctx.chat_guid, idempotent=True)
    members = items(result, "in_chat_members")
    lines = [_member_line(member) for member in members]
    await ctx.respond(ctx.fmt.section(ctx.t("groups.admins_title", count=len(members)), lines or ["-"]))


@command(
    "adminlist",
    description="Admins of this group with their rights",
    description_fa="ادمین‌های گروه همراه با دسترسی‌ها",
    category=CATEGORY,
    chat_types=GROUP,
)
async def adminlist_command(ctx: Context) -> None:
    """Admins and access lists (at most 15 lookups)."""
    result = await ctx.client.call(ctx.api.get_group_admin_members, ctx.chat_guid, idempotent=True)
    lines = []
    for member in items(result, "in_chat_members")[:15]:
        lines.append(_member_line(member))
        if member.join_type == "Creator":
            lines.append(f"   ↳ {ctx.t('groups.all_rights')}")
            continue
        access = await ctx.client.call(
            ctx.api.get_group_admin_access_list, ctx.chat_guid, str(member.member_guid), idempotent=True
        )
        rights = access.find_keys("access_list") if access is not None else None
        lines.append(f"   ↳ {', '.join(rights) if isinstance(rights, list) and rights else '-'}")
    await ctx.respond(ctx.fmt.section(ctx.t("groups.adminlist_title"), lines or ["-"]))


@command(
    "invitelink",
    usage="[new]",
    description="Show the invite link of this group or channel, or revoke it and create a new one",
    description_fa="نمایش لینک دعوت گروه یا کانال، یا ساخت لینک جدید",
    category=CATEGORY,
    chat_types=["group", "channel"],
)
async def invitelink_command(ctx: Context) -> None:
    """Current link; ``new`` revokes it after confirmation."""
    is_group = ctx.chat_type == "group"
    if ctx.args.get(0) == "new":
        await ensure_right(ctx, "SetJoinLink")

        async def renew() -> str:
            setter = ctx.api.set_group_link if is_group else ctx.api.set_channel_link
            result = await ctx.client.call(setter, ctx.chat_guid)
            return ctx.t("groups.link", link=result.find_keys("join_link") or "-")

        await ctx.confirm(ctx.t("groups.link_review"), renew)
        return
    getter = ctx.api.get_group_link if is_group else ctx.api.get_channel_link
    result = await ctx.client.call(getter, ctx.chat_guid, idempotent=True)
    await ctx.respond(ctx.t("groups.link", link=result.find_keys("join_link") or "-"))


@command(
    "join",
    usage="<invite link | @channel | channel guid>",
    description="Join a group or channel",
    description_fa="عضویت در گروه یا کانال",
    category=CATEGORY,
    min_args=1,
)
async def join_command(ctx: Context) -> None:
    """Route group links, channel links, guids and usernames to the right RubX call."""
    target = (ctx.args.get(0) or "").strip()
    if utils.is_group_link(target):
        await ctx.client.call(ctx.api.join_group, target)
    elif utils.is_channel_link(target):
        await ctx.client.call(ctx.api.join_channel_by_link, target)
    elif target.startswith("c0"):
        await ctx.client.call(ctx.api.join_channel_action, target, "Join")
    elif target.startswith("@"):
        result = await ctx.client.call(ctx.api.get_object_by_username, target.lstrip("@"), idempotent=True)
        guid = result.find_keys("channel_guid") if result is not None else None
        if not isinstance(guid, str):
            raise UserError("groups.join_unsupported")
        await ctx.client.call(ctx.api.join_channel_action, guid, "Join")
    else:
        raise UserError("groups.join_unsupported")
    await ctx.respond(ctx.t("groups.joined"))


@command(
    "leave",
    usage="[group or channel guid]",
    description="Leave this or another group or channel (asks for confirmation)",
    description_fa="ترک این گروه/کانال یا یک گروه/کانال دیگر (با تایید)",
    category=CATEGORY,
)
async def leave_command(ctx: Context) -> None:
    """Leave after confirmation."""
    target = ctx.args.get(0) or ctx.chat_guid
    if not target.startswith(("g0", "c0")):
        raise UserError("groups.leave_invalid")
    name = await display_name(ctx.app, target)

    async def run() -> str | None:
        text = ctx.t("groups.left", name=name)
        if target != ctx.chat_guid:
            await ctx.client.call(ctx.api.leave_chat, target)
            return text
        await ctx.respond(text)
        await ctx.client.call(ctx.api.leave_chat, target)
        return None

    await ctx.confirm(ctx.t("groups.leave_review", name=name), run)


@command(
    "creategroup",
    usage='"<title>" <user> [user...]',
    description="Create a group with up to 5 explicitly listed members",
    description_fa="ساخت گروه با حداکثر ۵ عضو مشخص",
    category=CATEGORY,
    min_args=2,
)
async def creategroup_command(ctx: Context) -> None:
    """``add_group`` with a small, explicit member list (no mass invites)."""
    title = ctx.args.get(0) or ""
    if not 1 <= len(title) <= 64:
        raise UserError("account.too_long")
    raw_members = ctx.args.args[1:]
    if len(raw_members) > MAX_NEW_GROUP_MEMBERS:
        raise UserError("groups.too_many_members", limit=MAX_NEW_GROUP_MEMBERS)
    members = []
    for value in raw_members:
        guid = await ctx.resolve_user(value, use_reply=False)
        if guid is None:
            raise UserError("error.user_not_found", user=value)
        members.append(guid)
    result = await ctx.client.call(ctx.api.add_group, title, members)
    guid = result.find_keys("group_guid")
    await ctx.respond(ctx.t("groups.created", title=title, guid=guid or "-"))


async def _edit_info(ctx: Context, **fields: Any) -> None:
    await ensure_right(ctx, "ChangeInfo")
    await ctx.client.call(ctx.api.edit_group_info, ctx.chat_guid, **fields)


@command(
    "renamegroup",
    usage="<title>",
    description="Rename this group",
    description_fa="تغییر نام گروه",
    category=CATEGORY,
    chat_types=GROUP,
    min_args=1,
)
async def renamegroup_command(ctx: Context) -> None:
    """Change the title (needs ChangeInfo)."""
    title = ctx.args.text_after(0)
    if len(title) > 64:
        raise UserError("account.too_long")
    await _edit_info(ctx, title=title)
    await ctx.respond(ctx.t("groups.renamed", title=title))


@command(
    "setdescription",
    aliases=["setdesc"],
    usage="<text>",
    description="Change the description of this group",
    description_fa="تغییر توضیحات گروه",
    category=CATEGORY,
    chat_types=GROUP,
    min_args=1,
)
async def setdescription_command(ctx: Context) -> None:
    """Change the description (needs ChangeInfo)."""
    text = ctx.args.text_after(0)
    if len(text) > 255:
        raise UserError("account.too_long")
    await _edit_info(ctx, description=text)
    await ctx.respond(ctx.t("groups.description_set"))


@command(
    "slowmode",
    usage="<0|10|30|60|300|900|3600|off>",
    description="Set the slow mode interval of this group",
    description_fa="تنظیم حالت آهسته گروه",
    category=CATEGORY,
    chat_types=GROUP,
    min_args=1,
)
async def slowmode_command(ctx: Context) -> None:
    """Change slow mode (needs ChangeInfo)."""
    raw = (ctx.args.get(0) or "").lower()
    seconds = 0 if raw == "off" else ctx.args.int(0)
    if seconds not in SLOW_MODE_VALUES:
        raise UserError("groups.slow_mode_values", values=", ".join(map(str, SLOW_MODE_VALUES)))
    await _edit_info(ctx, slow_mode=seconds)
    await ctx.respond(ctx.t("groups.slow_mode_set", seconds=seconds))


@command(
    "setphoto",
    usage="(reply to a photo)",
    description="Set the replied photo as the group picture",
    description_fa="تنظیم عکس ریپلای‌شده به عنوان عکس گروه",
    category=CATEGORY,
    chat_types=GROUP,
    requires_reply=True,
)
async def setphoto_command(ctx: Context) -> None:
    """Upload the replied photo as the group avatar (needs ChangeInfo)."""
    await ensure_right(ctx, "ChangeInfo")
    replied = await ctx.require_reply()
    if not replied.photo:
        raise UserError("account.photo_required")
    data, _ = await download_media(ctx, replied)
    await ctx.client.call(ctx.api.upload_avatar, ctx.chat_guid, data, file_name="group.jpg")
    await ctx.respond(ctx.t("groups.photo_set"))


@command(
    "setrules",
    usage="<text> | clear",
    description="Set the rules of this group",
    description_fa="تنظیم قوانین گروه",
    category=CATEGORY,
    chat_types=GROUP,
    min_args=1,
)
async def setrules_command(ctx: Context) -> None:
    """Store the rules text."""
    settings = await get_settings(ctx.app, ctx.chat_guid)
    text = ctx.args.text_after(0)
    settings.rules = "" if text == "clear" else text[:3000]
    await save_settings(ctx.app, ctx.chat_guid, settings)
    await ctx.respond(ctx.t("groups.rules_set"))


@command(
    "rules",
    description="Show the rules of this group",
    description_fa="نمایش قوانین گروه",
    category=CATEGORY,
    chat_types=GROUP,
    permission=Level.PUBLIC,
    cooldown=60,
)
async def rules_command(ctx: Context) -> None:
    """Rules text (members may use it; one use per minute each)."""
    settings = await get_settings(ctx.app, ctx.chat_guid)
    if not settings.rules:
        if ctx.level >= Level.SUDO:
            await ctx.respond(ctx.t("groups.no_rules"))
        return
    await ctx.respond(ctx.fmt.section(ctx.t("groups.rules_title"), settings.rules.splitlines()))


async def _greeting(ctx: Context, kind: str) -> None:
    settings = await get_settings(ctx.app, ctx.chat_guid)
    action = (ctx.args.get(0) or "").lower()
    enabled_attr, text_attr = f"{kind}_enabled", kind
    if action in ("on", "off"):
        if action == "on" and not getattr(settings, text_attr):
            raise UserError("groups.greeting_text_first", kind=kind)
        setattr(settings, enabled_attr, action == "on")
    elif action:
        setattr(settings, text_attr, ctx.args.text_after(0)[:1000])
        setattr(settings, enabled_attr, True)
    else:
        state = ctx.t("common.on") if getattr(settings, enabled_attr) else ctx.t("common.off")
        await ctx.respond(
            ctx.t("groups.greeting_show", kind=kind, state=state, text=getattr(settings, text_attr) or "-")
        )
        return
    await save_settings(ctx.app, ctx.chat_guid, settings)
    state = ctx.t("common.on") if getattr(settings, enabled_attr) else ctx.t("common.off")
    await ctx.respond(ctx.t("groups.greeting_set", kind=kind, state=state))


@command(
    "welcome",
    usage="[on|off|<text with {name} and {group}>]",
    description="Welcome message for new members of this group",
    description_fa="پیام خوش‌آمد برای اعضای جدید گروه",
    category=CATEGORY,
    chat_types=GROUP,
)
async def welcome_command(ctx: Context) -> None:
    """Show, set or toggle the welcome message."""
    await _greeting(ctx, "welcome")


@command(
    "goodbye",
    usage="[on|off|<text with {name} and {group}>]",
    description="Goodbye message when members leave this group",
    description_fa="پیام خداحافظی هنگام خروج اعضا",
    category=CATEGORY,
    chat_types=GROUP,
)
async def goodbye_command(ctx: Context) -> None:
    """Show, set or toggle the goodbye message."""
    await _greeting(ctx, "goodbye")
