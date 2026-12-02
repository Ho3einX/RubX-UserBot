"""Commands for auto replies, auto save, auto forward, auto filter and auto formatting."""

from __future__ import annotations

import re

from userbot.core.command import command
from userbot.core.context import Context, UserError
from userbot.core.formatting import truncate
from userbot.core.helpers import ensure_right, resolve_chat, short_guid
from userbot.core.modtools import get_settings, save_settings
from userbot.database.models import Rule
from userbot.database.repo import DuplicateError
from userbot.plugins.automation.engine import invalidate

CATEGORY = "automation"
MAX_RULES = {"reply": 50, "autosave": 20, "autoforward": 5}
MIN_COOLDOWN = 10
ANY_COOLDOWN = 300


def _on_off(ctx: Context, value: bool) -> str:
    return ctx.t("common.on") if value else ctx.t("common.off")


def _describe(ctx: Context, rule: Rule) -> str:
    where = ctx.t("auto.scope_private") if rule.scope == "private" else short_guid(rule.chat_guid)
    state = "✅" if rule.enabled else "⏸"
    target = f" → {short_guid(rule.target_guid)}" if rule.target_guid else ""
    answer = f" ⇒ {truncate(rule.response, 40)}" if rule.response else ""
    return f"{state} `#{rule.id}` {rule.kind} [{where}] {rule.match_type}:{truncate(rule.trigger, 30)}{target}{answer}"


async def _add_rule(
    ctx: Context,
    kind: str,
    *,
    scope: str,
    chat_guid: str | None,
    trigger: str,
    match_type: str,
    response: str = "",
    target_guid: str | None = None,
    cooldown: float = 60.0,
) -> Rule:
    existing = await ctx.app.repos.rules.find(kind=kind)
    if len(existing) >= MAX_RULES[kind]:
        raise UserError("auto.too_many", limit=MAX_RULES[kind])
    try:
        rule = await ctx.app.repos.rules.add(
            kind, scope, chat_guid, trigger, match_type, response, target_guid=target_guid, cooldown=cooldown
        )
    except DuplicateError as error:
        raise UserError("error.duplicate") from error
    invalidate(ctx.app)
    return rule


def _hint(ctx: Context) -> str:
    if ctx.app.prefs.get("automation_enabled"):
        return ""
    return "\n" + ctx.t("auto.master_off_hint", prefix=ctx.prefix)


@command(
    "autoreply",
    usage="[on|off]",
    description="Master switch of all automation (off by default)",
    description_fa="کلید اصلی همه خودکارسازی‌ها (پیش‌فرض خاموش)",
    category=CATEGORY,
)
async def autoreply_command(ctx: Context) -> None:
    """Turn the automation engine on or off."""
    choice = (ctx.args.get(0) or "").lower()
    if choice in ("on", "off"):
        await ctx.app.prefs.set("automation_enabled", choice == "on")
    state = _on_off(ctx, bool(ctx.app.prefs.get("automation_enabled")))
    await ctx.respond(ctx.t("auto.master", state=state))


@command(
    "addreply",
    usage="<here|private> <trigger|*> | <answer>  [--exact|--regex] [--cooldown=SECONDS]",
    description="Add an automatic reply for this chat or for private chats",
    description_fa="افزودن پاسخ خودکار برای این چت یا چت‌های خصوصی",
    category=CATEGORY,
    min_args=2,
)
async def addreply_command(ctx: Context) -> None:
    """Create a reply rule with explicit scope, match type and cooldown."""
    scope_word = (ctx.args.get(0) or "").lower()
    if scope_word not in ("here", "private"):
        raise UserError("error.usage", usage=ctx.usage())
    body = re.sub(r"\s--[a-z]+(=\S+)?", "", " " + ctx.args.text_after(1)).strip()
    trigger, sep, answer = body.partition("|")
    trigger, answer = trigger.strip(), answer.strip()
    if not sep or not trigger or not answer or len(trigger) > 200:
        raise UserError("error.usage", usage=ctx.usage())
    match_type = "exact" if ctx.args.flag("exact") else "regex" if ctx.args.flag("regex") else "contains"
    if trigger == "*":
        match_type = "any"
    if match_type == "regex":
        try:
            re.compile(trigger)
        except re.error as error:
            raise UserError("error.invalid_value", detail=str(error)) from error
    try:
        cooldown = int(str(ctx.args.flags.get("cooldown") or (ANY_COOLDOWN if match_type == "any" else 60)))
    except ValueError as error:
        raise UserError("error.invalid_value", detail="cooldown") from error
    minimum = ANY_COOLDOWN if match_type == "any" else MIN_COOLDOWN
    cooldown = max(minimum, min(cooldown, 86400))
    scope = "chat" if scope_word == "here" else "private"
    rule = await _add_rule(
        ctx,
        "reply",
        scope=scope,
        chat_guid=ctx.chat_guid if scope == "chat" else None,
        trigger=trigger,
        match_type=match_type,
        response=answer[:2000],
        cooldown=cooldown,
    )
    await ctx.respond(ctx.t("auto.rule_added", id=rule.id) + _hint(ctx))


@command(
    "delreply",
    usage="<id>",
    description="Delete an automatic reply",
    description_fa="حذف پاسخ خودکار",
    category=CATEGORY,
    min_args=1,
)
async def delreply_command(ctx: Context) -> None:
    """Delete a reply rule by id."""
    rule_id = ctx.args.int(0, minimum=1)
    removed = await ctx.app.repos.rules.delete(rule_id, kind="reply")
    invalidate(ctx.app)
    await ctx.respond(ctx.t("auto.rule_removed", id=rule_id) if removed else ctx.t("error.not_found"))


@command(
    "replies",
    description="List automatic replies",
    description_fa="فهرست پاسخ‌های خودکار",
    category=CATEGORY,
)
async def replies_command(ctx: Context) -> None:
    """Every reply rule."""
    rules = await ctx.app.repos.rules.find(kind="reply")
    lines = [_describe(ctx, rule) for rule in rules]
    await ctx.respond(ctx.fmt.section(ctx.t("auto.replies_title", count=len(rules)), lines or ["-"]))


@command(
    "autosave",
    usage="[add <keyword|media|*> | del <id>]",
    description="Save matching messages of this chat to Saved Messages",
    description_fa="ذخیره خودکار پیام‌های منطبق این چت در پیام‌های ذخیره‌شده",
    category=CATEGORY,
)
async def autosave_command(ctx: Context) -> None:
    """Manage auto-save rules of the current chat."""
    action = (ctx.args.get(0) or "").lower()
    if action == "add":
        trigger = ctx.args.rest(1).strip()
        if not trigger:
            raise UserError("error.usage", usage=ctx.usage())
        match_type = "media" if trigger == "media" else "any" if trigger == "*" else "contains"
        rule = await _add_rule(
            ctx, "autosave", scope="chat", chat_guid=ctx.chat_guid, trigger=trigger, match_type=match_type, cooldown=0
        )
        await ctx.respond(ctx.t("auto.rule_added", id=rule.id) + _hint(ctx))
        return
    if action == "del":
        rule_id = ctx.args.int(1, minimum=1)
        removed = await ctx.app.repos.rules.delete(rule_id, kind="autosave")
        invalidate(ctx.app)
        await ctx.respond(ctx.t("auto.rule_removed", id=rule_id) if removed else ctx.t("error.not_found"))
        return
    rules = await ctx.app.repos.rules.find(kind="autosave", chat_guid=ctx.chat_guid)
    await ctx.respond(
        ctx.fmt.section(ctx.t("auto.autosave_title", count=len(rules)), [_describe(ctx, r) for r in rules] or ["-"])
    )


@command(
    "autoforward",
    usage="[add <target chat|@username> [keyword|media|*] | del <id>]",
    description="Forward matching messages of this chat to one target chat (max 5 rules, rate limited)",
    description_fa="فوروارد خودکار پیام‌های منطبق این چت به یک چت مقصد (حداکثر ۵ قانون، با محدودیت نرخ)",
    category=CATEGORY,
)
async def autoforward_command(ctx: Context) -> None:
    """Manage auto-forward rules of the current chat."""
    action = (ctx.args.get(0) or "").lower()
    if action == "add":
        target_raw = ctx.args.get(1)
        if not target_raw:
            raise UserError("error.usage", usage=ctx.usage())
        target = await resolve_chat(ctx, target_raw)
        if target == ctx.chat_guid:
            raise UserError("auto.same_chat")
        trigger = ctx.args.rest(2).strip() or "*"
        match_type = "media" if trigger == "media" else "any" if trigger == "*" else "contains"
        rule = await _add_rule(
            ctx,
            "autoforward",
            scope="chat",
            chat_guid=ctx.chat_guid,
            trigger=trigger,
            match_type=match_type,
            target_guid=target,
            cooldown=0,
        )
        await ctx.respond(ctx.t("auto.rule_added", id=rule.id) + _hint(ctx))
        return
    if action == "del":
        rule_id = ctx.args.int(1, minimum=1)
        removed = await ctx.app.repos.rules.delete(rule_id, kind="autoforward")
        invalidate(ctx.app)
        await ctx.respond(ctx.t("auto.rule_removed", id=rule_id) if removed else ctx.t("error.not_found"))
        return
    rules = await ctx.app.repos.rules.find(kind="autoforward")
    await ctx.respond(
        ctx.fmt.section(ctx.t("auto.autoforward_title", count=len(rules)), [_describe(ctx, r) for r in rules] or ["-"])
    )


@command(
    "autofilter",
    usage="[on|off]",
    description="Delete messages containing filtered words in this group (see .addword)",
    description_fa="حذف خودکار پیام‌های دارای کلمات ممنوع در این گروه (نگاه کنید به .addword)",
    category=CATEGORY,
    chat_types=["group"],
)
async def autofilter_command(ctx: Context) -> None:
    """Toggle the moderation word filter of this group."""
    settings = await get_settings(ctx.app, ctx.chat_guid)
    choice = (ctx.args.get(0) or "").lower()
    if choice in ("on", "off"):
        if choice == "on":
            await ensure_right(ctx, "DeleteGlobalAllMessages")
            settings.mod_enabled = True
        settings.word_filter = choice == "on"
        await save_settings(ctx.app, ctx.chat_guid, settings)
    await ctx.respond(ctx.t("groups.switch_set", name="autofilter", state=_on_off(ctx, settings.word_filter)))


@command(
    "autoformat",
    usage="[on|off]",
    description="Format your own messages that contain Markdown automatically",
    description_fa="قالب‌بندی خودکار پیام‌های خودتان که Markdown دارند",
    category=CATEGORY,
)
async def autoformat_command(ctx: Context) -> None:
    """Toggle auto formatting (stored in the plugin configuration)."""
    handle = ctx.app.plugins.handles["automation"]
    choice = (ctx.args.get(0) or "").lower()
    if choice in ("on", "off"):
        await handle.set_config("autoformat", choice == "on")
    state = bool((await handle.get_config()).get("autoformat"))
    await ctx.respond(ctx.t("groups.switch_set", name="autoformat", state=_on_off(ctx, state)))


@command(
    "automations",
    usage="[on|off <id>]",
    description="Overview of every automation; switch one rule on or off",
    description_fa="نمای کلی خودکارسازی‌ها؛ روشن یا خاموش کردن یک قانون",
    category=CATEGORY,
)
async def automations_command(ctx: Context) -> None:
    """Master switch, limits, rules and scheduled tasks."""
    action = (ctx.args.get(0) or "").lower()
    if action in ("on", "off"):
        rule_id = ctx.args.int(1, minimum=1)
        done = await ctx.app.repos.rules.set_enabled(rule_id, action == "on")
        invalidate(ctx.app)
        await ctx.respond(
            ctx.t("auto.rule_toggled", id=rule_id, state=_on_off(ctx, action == "on"))
            if done
            else ctx.t("error.not_found")
        )
        return
    prefs = ctx.app.prefs
    rules = await ctx.app.repos.rules.find()
    rules = [rule for rule in rules if rule.kind != "filter"]
    tasks = await ctx.app.repos.jobs.of_kind("autotask")
    reminders = await ctx.app.repos.jobs.active("reminder")
    lines = ctx.fmt.kv(
        [
            (ctx.t("auto.master_label"), _on_off(ctx, bool(prefs.get("automation_enabled")))),
            (
                ctx.t("auto.limits"),
                f"{prefs.get('automation_hourly_limit')}/h, {prefs.get('automation_chat_limit')}/h/chat",
            ),
            (ctx.t("auto.rules"), len(rules)),
            (ctx.t("auto.tasks"), sum(1 for task in tasks if task.enabled)),
            (ctx.t("auto.reminders"), len(reminders)),
        ]
    )
    lines.extend(_describe(ctx, rule) for rule in rules[:30])
    await ctx.respond(ctx.fmt.section(ctx.t("auto.title"), lines))


@command(
    "automationinfo",
    usage="<rule id>",
    description="Details and usage of one automation rule",
    description_fa="جزئیات و آمار یک قانون خودکارسازی",
    category=CATEGORY,
    min_args=1,
)
async def automationinfo_command(ctx: Context) -> None:
    """One rule in full."""
    rule = await ctx.app.repos.rules.get(ctx.args.int(0, minimum=1))
    if rule is None:
        raise UserError("error.not_found")
    pairs = [
        ("id", rule.id),
        (ctx.t("auto.kind"), rule.kind),
        (ctx.t("auto.scope"), rule.scope),
        (ctx.t("messaging.chat_id"), rule.chat_guid),
        (ctx.t("auto.trigger"), f"{rule.match_type}: {rule.trigger}"),
        (ctx.t("auto.answer"), rule.response),
        (ctx.t("auto.target"), rule.target_guid),
        (ctx.t("help.cooldown"), f"{rule.cooldown:g}s"),
        (ctx.t("help.enabled"), _on_off(ctx, rule.enabled)),
        (ctx.t("auto.hits"), rule.hits),
        (ctx.t("auto.last_hit"), ctx.when(rule.last_hit) if rule.last_hit else None),
    ]
    await ctx.respond(ctx.fmt.block(ctx.t("auto.info_title"), pairs))
