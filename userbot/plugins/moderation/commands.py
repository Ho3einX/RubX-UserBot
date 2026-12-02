"""Configuration commands of the automatic moderation engine."""

from __future__ import annotations

from dataclasses import asdict

from userbot.core.command import command
from userbot.core.context import Context, UserError
from userbot.core.helpers import display_name, ensure_right, short_guid
from userbot.core.modtools import get_settings, save_settings

CATEGORY = "moderation"
GROUP = ["group"]
SHOWN = (
    "mod_enabled",
    "antiflood",
    "flood_limit",
    "flood_window",
    "flood_action",
    "antispam",
    "repeat_limit",
    "antilink",
    "antiforward",
    "antibot",
    "word_filter",
    "warn_limit",
    "warn_action",
    "mute_duration",
    "locks",
)


@command(
    "mod",
    usage="[on|off]",
    description="Turn automatic moderation of this group on or off",
    description_fa="روشن یا خاموش کردن مدیریت خودکار این گروه",
    category=CATEGORY,
    chat_types=GROUP,
)
async def mod_command(ctx: Context) -> None:
    """Master switch for this group; needs delete rights to turn on."""
    settings = await get_settings(ctx.app, ctx.chat_guid)
    choice = (ctx.args.get(0) or "").lower()
    if choice in ("on", "off"):
        if choice == "on":
            await ensure_right(ctx, "DeleteGlobalAllMessages")
        settings.mod_enabled = choice == "on"
        await save_settings(ctx.app, ctx.chat_guid, settings)
    state = ctx.t("common.on") if settings.mod_enabled else ctx.t("common.off")
    await ctx.respond(ctx.t("mod.state", state=state))


@command(
    "modstatus",
    description="Moderation settings, lists and rules of this group",
    description_fa="تنظیمات، فهرست‌ها و قوانین مدیریت خودکار گروه",
    category=CATEGORY,
    chat_types=GROUP,
)
async def modstatus_command(ctx: Context) -> None:
    """Every setting plus list sizes."""
    settings = await get_settings(ctx.app, ctx.chat_guid)
    data = asdict(settings)
    repo = ctx.app.repos.groups
    pairs = [(key, ", ".join(data[key]) if isinstance(data[key], list) else data[key]) for key in SHOWN]
    pairs.extend(
        [
            (ctx.t("mod.words"), len(await repo.words(ctx.chat_guid))),
            (ctx.t("mod.link_rules"), len(await repo.link_rules(ctx.chat_guid))),
            (ctx.t("mod.whitelist"), len(await repo.list_members(ctx.chat_guid, "whitelist"))),
            (ctx.t("mod.blacklist"), len(await repo.list_members(ctx.chat_guid, "blacklist"))),
            (ctx.t("mod.muted"), len(await repo.list_members(ctx.chat_guid, "muted"))),
        ]
    )
    await ctx.respond(
        ctx.fmt.block(ctx.t("mod.status_title"), [(key, value if value != "" else "-") for key, value in pairs])
    )


@command(
    "modconfig",
    usage="<flood_limit|flood_window|flood_action|repeat_limit|mute_duration|warn_action|warn_limit> <value>",
    description="Change a moderation option of this group",
    description_fa="تغییر یک گزینه مدیریت خودکار گروه",
    category=CATEGORY,
    chat_types=GROUP,
    min_args=2,
)
async def modconfig_command(ctx: Context) -> None:
    """Validated numeric and choice options."""
    settings = await get_settings(ctx.app, ctx.chat_guid)
    key = (ctx.args.get(0) or "").lower()
    try:
        value = settings.set_option(key, ctx.args.get(1) or "")
    except KeyError:
        raise UserError("config.unknown", name=key) from None
    except ValueError as error:
        raise UserError("error.invalid_value", detail=str(error)) from error
    await save_settings(ctx.app, ctx.chat_guid, settings)
    await ctx.respond(ctx.t("config.set", name=key, value=value))


@command(
    "addword",
    usage="<word or phrase>",
    description="Add a filtered word (messages containing it are deleted)",
    description_fa="افزودن کلمه ممنوع (پیام‌های شامل آن حذف می‌شوند)",
    category=CATEGORY,
    chat_types=GROUP,
    min_args=1,
)
async def addword_command(ctx: Context) -> None:
    """Add a word and switch the word filter on."""
    word = ctx.args.rest().strip().lower()
    if len(word) > 64:
        raise UserError("account.too_long")
    added = await ctx.app.repos.groups.add_word(ctx.chat_guid, word)
    settings = await get_settings(ctx.app, ctx.chat_guid)
    if not settings.word_filter:
        settings.word_filter = True
        await save_settings(ctx.app, ctx.chat_guid, settings)
    ctx.app.cache.invalidate(f"words:{ctx.chat_guid}")
    await ctx.respond(ctx.t("mod.word_added", word=word) if added else ctx.t("error.duplicate"))


@command(
    "delword",
    usage="<word or phrase>",
    description="Remove a filtered word",
    description_fa="حذف کلمه ممنوع",
    category=CATEGORY,
    chat_types=GROUP,
    min_args=1,
)
async def delword_command(ctx: Context) -> None:
    """Remove a word."""
    word = ctx.args.rest().strip().lower()
    removed = await ctx.app.repos.groups.delete_word(ctx.chat_guid, word)
    ctx.app.cache.invalidate(f"words:{ctx.chat_guid}")
    await ctx.respond(ctx.t("mod.word_removed", word=word) if removed else ctx.t("error.not_found"))


@command(
    "words",
    description="List the filtered words of this group",
    description_fa="فهرست کلمات ممنوع گروه",
    category=CATEGORY,
    chat_types=GROUP,
)
async def words_command(ctx: Context) -> None:
    """Filtered words."""
    words = await ctx.app.repos.groups.words(ctx.chat_guid)
    await ctx.respond(ctx.fmt.section(ctx.t("mod.words_title", count=len(words)), ctx.fmt.bullets(words) or ["-"]))


@command(
    "addlinkrule",
    usage="[<domain or text> [allow|block]]",
    description="Allow or block links containing a pattern (no arguments lists the rules)",
    description_fa="مجاز یا ممنوع کردن لینک‌های شامل یک الگو (بدون ورودی: فهرست)",
    category=CATEGORY,
    chat_types=GROUP,
)
async def addlinkrule_command(ctx: Context) -> None:
    """Add a link rule or list them."""
    repo = ctx.app.repos.groups
    pattern = (ctx.args.get(0) or "").strip().lower()
    if not pattern:
        rules = await repo.link_rules(ctx.chat_guid)
        lines = [f"{'✅' if action == 'allow' else '⛔'} {item}" for item, action in rules]
        await ctx.respond(ctx.fmt.section(ctx.t("mod.link_rules_title", count=len(rules)), lines or ["-"]))
        return
    action = (ctx.args.get(1) or "block").lower()
    if action not in ("allow", "block") or len(pattern) > 100:
        raise UserError("error.usage", usage=ctx.usage())
    await repo.add_link_rule(ctx.chat_guid, pattern, action)
    await ctx.respond(ctx.t("mod.link_rule_added", pattern=pattern, action=action))


@command(
    "dellinkrule",
    usage="<domain or text>",
    description="Remove a link rule",
    description_fa="حذف قانون لینک",
    category=CATEGORY,
    chat_types=GROUP,
    min_args=1,
)
async def dellinkrule_command(ctx: Context) -> None:
    """Remove a link rule."""
    pattern = (ctx.args.get(0) or "").strip().lower()
    removed = await ctx.app.repos.groups.delete_link_rule(ctx.chat_guid, pattern)
    await ctx.respond(ctx.t("mod.link_rule_removed", pattern=pattern) if removed else ctx.t("error.not_found"))


async def _user_list(ctx: Context, name: str) -> None:
    repo = ctx.app.repos.groups
    action = (ctx.args.get(0) or "list").lower()
    if action == "list":
        members = await repo.list_members(ctx.chat_guid, name)
        lines = [f"{await display_name(ctx.app, guid)} — `{guid}`" for guid, _ in members[:40]]
        await ctx.respond(ctx.fmt.section(ctx.t(f"mod.{name}_title", count=len(members)), lines or ["-"]))
        return
    if action not in ("add", "del"):
        raise UserError("error.usage", usage=ctx.usage())
    guid = await ctx.resolve_user(ctx.args.get(1))
    if guid is None:
        raise UserError("error.usage", usage=ctx.usage())
    if guid == ctx.app.client.guid:
        raise UserError("account.self")
    if action == "add":
        await repo.list_add(ctx.chat_guid, guid, name)
        if name == "blacklist":
            settings = await get_settings(ctx.app, ctx.chat_guid)
            if not settings.mod_enabled:
                settings.mod_enabled = True
                await save_settings(ctx.app, ctx.chat_guid, settings)
        await repo.log(ctx.chat_guid, f"{name}_add", guid, "", ctx.author_guid)
        await ctx.respond(ctx.t("mod.list_added", user=short_guid(guid), list=name))
        return
    removed = await repo.list_remove(ctx.chat_guid, guid, name)
    await ctx.respond(
        ctx.t("mod.list_removed", user=short_guid(guid), list=name) if removed else ctx.t("error.not_found")
    )


@command(
    "whitelist",
    usage="list | add <user> | del <user>",
    description="Members the automatic moderation never touches",
    description_fa="اعضایی که مدیریت خودکار روی آن‌ها اعمال نمی‌شود",
    category=CATEGORY,
    chat_types=GROUP,
)
async def whitelist_command(ctx: Context) -> None:
    """Manage the whitelist."""
    await _user_list(ctx, "whitelist")


@command(
    "blacklist",
    usage="list | add <user> | del <user>",
    description="Members who are banned as soon as they write",
    description_fa="اعضایی که با اولین پیام مسدود می‌شوند",
    category=CATEGORY,
    chat_types=GROUP,
)
async def blacklist_command(ctx: Context) -> None:
    """Manage the blacklist."""
    await _user_list(ctx, "blacklist")


@command(
    "modlogs",
    usage="[count]",
    description="Actions taken by the automatic moderation",
    description_fa="اقدامات انجام‌شده توسط مدیریت خودکار",
    category=CATEGORY,
    chat_types=GROUP,
)
async def modlogs_command(ctx: Context) -> None:
    """Automatic actions only (``.audit`` shows everything)."""
    count = ctx.args.int(0, default=15, minimum=1, maximum=50)
    logs = [item for item in await ctx.app.repos.groups.logs(ctx.chat_guid, 200) if item.actor == "automod"][:count]
    lines = [
        f"{ctx.when(item.created_at, '%m-%d %H:%M')} {item.action} {short_guid(item.target_guid)} "
        f"{item.reason}".rstrip()
        for item in logs
    ]
    await ctx.respond(ctx.fmt.section(ctx.t("mod.logs_title", count=len(logs)), lines or ["-"]))


@command(
    "warnlimit",
    description="Show the warning limit and the action taken at the limit",
    description_fa="نمایش سقف اخطار و اقدام پس از آن",
    category=CATEGORY,
    chat_types=GROUP,
)
async def warnlimit_command(ctx: Context) -> None:
    """Current limit and action."""
    settings = await get_settings(ctx.app, ctx.chat_guid)
    action = ctx.t(f"groups.action_{settings.warn_action}")
    await ctx.respond(ctx.t("mod.warnlimit", limit=settings.warn_limit, action=action))


@command(
    "setwarnlimit",
    usage="<1-20> [ban|kick|mute]",
    description="Set the warning limit and optionally the action",
    description_fa="تنظیم سقف اخطار و در صورت نیاز اقدام پس از آن",
    category=CATEGORY,
    chat_types=GROUP,
    min_args=1,
)
async def setwarnlimit_command(ctx: Context) -> None:
    """Validated limit and action."""
    settings = await get_settings(ctx.app, ctx.chat_guid)
    try:
        settings.set_option("warn_limit", ctx.args.get(0) or "")
        if ctx.args.get(1):
            settings.set_option("warn_action", ctx.args.get(1) or "")
    except ValueError as error:
        raise UserError("error.invalid_value", detail=str(error)) from error
    await save_settings(ctx.app, ctx.chat_guid, settings)
    action = ctx.t(f"groups.action_{settings.warn_action}")
    await ctx.respond(ctx.t("mod.warnlimit", limit=settings.warn_limit, action=action))
