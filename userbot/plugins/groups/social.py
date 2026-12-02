"""Keyword filters, greetings, internal reports and the audit log."""

from __future__ import annotations

import re
from typing import Any

from userbot.config.permissions import Level
from userbot.core.command import command, on_message
from userbot.core.context import Context, MessageEvent, UserError
from userbot.core.helpers import display_name, short_guid
from userbot.core.modtools import get_settings, save_settings
from userbot.core.ratelimit import SlidingWindow
from userbot.database.repo import DuplicateError

CATEGORY = "groups"
GROUP = ["group"]
FILTER_KIND = "filter"
MAX_FILTERS = 50
JOIN_EVENTS = {"AddedGroupMembers", "JoinedGroupByLink", "JoinedGroup"}
LEAVE_EVENTS = {"LeaveGroup", "RemoveGroupMembers"}

filter_limiter = SlidingWindow(limit=1, window=10.0)
greeting_limiter = SlidingWindow(limit=5, window=60.0)
report_limiter = SlidingWindow(limit=10, window=3600.0)


@command(
    "filter",
    usage="[on|off]",
    description="Turn keyword filters (automatic answers) of this group on or off",
    description_fa="روشن یا خاموش کردن فیلترهای کلمه‌ای (پاسخ خودکار) گروه",
    category=CATEGORY,
    chat_types=GROUP,
)
async def filter_command(ctx: Context) -> None:
    """Toggle the filters of this group."""
    settings = await get_settings(ctx.app, ctx.chat_guid)
    choice = (ctx.args.get(0) or "").lower()
    if choice in ("on", "off"):
        settings.filters_enabled = choice == "on"
        await save_settings(ctx.app, ctx.chat_guid, settings)
    state = ctx.t("common.on") if settings.filters_enabled else ctx.t("common.off")
    await ctx.respond(ctx.t("groups.switch_set", name="filter", state=state))


@command(
    "filters",
    description="List the keyword filters of this group",
    description_fa="فهرست فیلترهای کلمه‌ای گروه",
    category=CATEGORY,
    chat_types=GROUP,
    permission=Level.SUDO,
)
async def filters_command(ctx: Context) -> None:
    """Keyword → answer pairs."""
    rules = await ctx.app.repos.rules.find(kind=FILTER_KIND, chat_guid=ctx.chat_guid)
    lines = [f"`{rule.trigger}` → {rule.response[:50]}" for rule in rules]
    await ctx.respond(ctx.fmt.section(ctx.t("groups.filters_title", count=len(rules)), lines or ["-"]))


@command(
    "addfilter",
    usage="<keyword> | <answer>",
    description="Answer automatically when a member says a keyword",
    description_fa="پاسخ خودکار وقتی عضوی کلمه‌ای را بگوید",
    category=CATEGORY,
    chat_types=GROUP,
    min_args=1,
)
async def addfilter_command(ctx: Context) -> None:
    """Create a filter (``keyword | answer``)."""
    keyword, sep, answer = ctx.args.text_after(0).partition("|")
    keyword, answer = keyword.strip().lower(), answer.strip()
    if not sep or not keyword or not answer or len(keyword) > 64:
        raise UserError("error.usage", usage=ctx.usage())
    existing = await ctx.app.repos.rules.find(kind=FILTER_KIND, chat_guid=ctx.chat_guid)
    if len(existing) >= MAX_FILTERS:
        raise UserError("groups.too_many_filters", limit=MAX_FILTERS)
    try:
        await ctx.app.repos.rules.add(FILTER_KIND, "chat", ctx.chat_guid, keyword, "word", answer[:1000], cooldown=10)
    except DuplicateError as error:
        raise UserError("error.duplicate") from error
    ctx.app.cache.invalidate(f"filters:{ctx.chat_guid}")
    settings = await get_settings(ctx.app, ctx.chat_guid)
    note = "" if settings.filters_enabled else "\n" + ctx.t("groups.filters_off_hint", prefix=ctx.prefix)
    await ctx.respond(ctx.t("groups.filter_added", keyword=keyword) + note)


@command(
    "removefilter",
    aliases=["delfilter"],
    usage="<keyword>",
    description="Remove a keyword filter",
    description_fa="حذف فیلتر کلمه‌ای",
    category=CATEGORY,
    chat_types=GROUP,
    min_args=1,
)
async def removefilter_command(ctx: Context) -> None:
    """Delete a filter by keyword."""
    keyword = ctx.args.rest().strip().lower()
    removed = await ctx.app.repos.rules.delete_trigger(FILTER_KIND, ctx.chat_guid, keyword)
    ctx.app.cache.invalidate(f"filters:{ctx.chat_guid}")
    await ctx.respond(ctx.t("groups.filter_removed", keyword=keyword) if removed else ctx.t("error.not_found"))


def keyword_matches(keyword: str, text: str) -> bool:
    """Whole-word, case-insensitive match that also works for Persian text."""
    pattern = r"(?<![\w])" + re.escape(keyword) + r"(?![\w])"
    return re.search(pattern, text, re.IGNORECASE) is not None


@on_message(name="filters", priority=60, chat_types=GROUP)
async def filter_handler(event: MessageEvent) -> None:
    """Answer the first matching filter, at most once per 10 seconds per group."""
    text = event.text
    if not text or event.message.is_event:
        return
    settings = await get_settings(event.app, event.chat_guid)
    if not settings.filters_enabled:
        return
    rules = await event.app.cache.get_or_set(
        f"filters:{event.chat_guid}",
        lambda: event.app.repos.rules.find(kind=FILTER_KIND, chat_guid=event.chat_guid),
        ttl=30,
    )
    for rule in rules:
        if rule.enabled and keyword_matches(rule.trigger, text):
            if not filter_limiter.allow(event.chat_guid):
                return
            await event.client.send_text(event.chat_guid, rule.response, reply_to=event.message_id)
            await event.app.repos.rules.hit(rule.id)
            return


def _event_members(data: Any) -> list[str]:
    """Guids of the members an event message is about (unverified live shape, tolerant)."""
    guids: list[str] = []
    peers = data.find_keys("peer_objects") if data is not None else None
    if isinstance(peers, list):
        guids.extend(str(peer.object_guid) for peer in peers if getattr(peer, "object_guid", None))
    if not guids and data is not None:
        performer = data.find_keys("performer_object")
        guid = performer.object_guid if performer is not None else None
        if guid:
            guids.append(str(guid))
    return guids


@on_message(name="greetings", priority=55, include_own=True, chat_types=GROUP)
async def greeting_handler(event: MessageEvent) -> None:
    """Welcome joiners and say goodbye to leavers, when enabled for the group."""
    if not event.message.is_event:
        return
    data = event.message.event_data
    kind = str(data.find_keys("type") or "") if data is not None else ""
    if kind in JOIN_EVENTS:
        attr = "welcome"
    elif kind in LEAVE_EVENTS:
        attr = "goodbye"
    else:
        return
    settings = await get_settings(event.app, event.chat_guid)
    template = getattr(settings, attr)
    if not getattr(settings, f"{attr}_enabled") or not template:
        return
    members = [guid for guid in _event_members(data) if guid != event.app.client.guid][:5]
    if not members or not greeting_limiter.allow(event.chat_guid):
        return
    names = ", ".join([await display_name(event.app, guid) for guid in members])
    group = await display_name(event.app, event.chat_guid)
    text = template.replace("{name}", names).replace("{group}", group)
    await event.client.send_text(event.chat_guid, text)


@command(
    "report",
    usage="[reason] (reply)",
    description="Report a message to this group's admins (internal, not a Rubika report)",
    description_fa="گزارش پیام به ادمین‌های گروه (داخلی، نه گزارش به روبیکا)",
    category=CATEGORY,
    chat_types=GROUP,
    permission=Level.PUBLIC,
    requires_reply=True,
    cooldown=120,
)
async def report_command(ctx: Context) -> None:
    """Store an internal report and notify the owner in Saved Messages, when reports are enabled."""
    settings = await get_settings(ctx.app, ctx.chat_guid)
    if not settings.reports_enabled:
        if ctx.level >= Level.SUDO:
            await ctx.respond(ctx.t("groups.reports_off", prefix=ctx.prefix))
        return
    if not report_limiter.allow(ctx.chat_guid):
        return
    replied = await ctx.get_reply()
    target = str(replied.author_guid) if replied is not None and replied.author_guid else None
    reason = ctx.args.rest()[:200]
    report_id = await ctx.app.repos.groups.add_report(
        ctx.chat_guid, ctx.author_guid, target, ctx.reply_message_id, reason
    )
    group = await display_name(ctx.app, ctx.chat_guid)
    notice = ctx.t(
        "groups.report_notice",
        id=report_id,
        group=group,
        reporter=short_guid(ctx.author_guid),
        target=short_guid(target),
        reason=reason or "-",
    )
    me = ctx.app.client.guid
    if me:
        await ctx.client.send_text(me, notice)
    await ctx.reply(ctx.t("groups.reported"))


@command(
    "reports",
    usage="[on|off|close <id>]",
    description="Open internal reports of this group; switch reporting on or off",
    description_fa="گزارش‌های داخلی باز گروه؛ روشن یا خاموش کردن گزارش‌دهی",
    category=CATEGORY,
    chat_types=GROUP,
)
async def reports_command(ctx: Context) -> None:
    """List, toggle or close reports."""
    action = (ctx.args.get(0) or "").lower()
    repo = ctx.app.repos.groups
    if action in ("on", "off"):
        settings = await get_settings(ctx.app, ctx.chat_guid)
        settings.reports_enabled = action == "on"
        await save_settings(ctx.app, ctx.chat_guid, settings)
        state = ctx.t("common.on") if action == "on" else ctx.t("common.off")
        await ctx.respond(ctx.t("groups.switch_set", name="reports", state=state))
        return
    if action == "close":
        report_id = ctx.args.int(1, minimum=1)
        closed = await repo.close_report(ctx.chat_guid, report_id)
        await ctx.respond(ctx.t("groups.report_closed", id=report_id) if closed else ctx.t("error.not_found"))
        return
    reports = await repo.reports(ctx.chat_guid)
    lines = [
        f"#{item.id} {ctx.when(item.created_at)} {short_guid(item.reporter_guid)} → {short_guid(item.target_guid)}: "
        f"{item.reason or '-'}"
        for item in reports
    ]
    await ctx.respond(ctx.fmt.section(ctx.t("groups.reports_title", count=len(reports)), lines or ["-"]))


@command(
    "audit",
    usage="[count]",
    description="Moderation log of this group (manual and automatic actions)",
    description_fa="گزارش اقدامات مدیریتی گروه (دستی و خودکار)",
    category=CATEGORY,
    chat_types=GROUP,
)
async def audit_command(ctx: Context) -> None:
    """Newest moderation log entries."""
    count = ctx.args.int(0, default=15, minimum=1, maximum=50)
    logs = await ctx.app.repos.groups.logs(ctx.chat_guid, count)
    lines = [
        f"{ctx.when(item.created_at, '%m-%d %H:%M')} {item.action} {short_guid(item.target_guid)} "
        f"({'auto' if item.actor == 'automod' else short_guid(item.actor)}) {item.reason}".rstrip()
        for item in logs
    ]
    await ctx.respond(ctx.fmt.section(ctx.t("groups.audit_title", count=len(logs)), lines or ["-"]))
