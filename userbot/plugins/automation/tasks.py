"""Recurring automation tasks and personal reminders."""

from __future__ import annotations

from userbot.core.command import command
from userbot.core.context import Context, UserError
from userbot.core.formatting import human_duration, parse_duration, truncate
from userbot.core.helpers import resolve_chat, short_guid
from userbot.core.scheduler import SchedulerError
from userbot.core.timeparse import TimeParseError, parse_when
from userbot.database.models import Job
from userbot.database.repo import DuplicateError

CATEGORY = "automation"
AUTOTASK = "autotask"
REMINDER = "reminder"
MAX_TASKS = 10
MIN_TASK_INTERVAL = 900


def _schedule_text(ctx: Context, job: Job) -> str:
    if job.interval:
        return ctx.t("auto.every", interval=human_duration(job.interval))
    if job.daily_time:
        return ctx.t("auto.daily", time=job.daily_time)
    return ctx.when(job.next_run)


def _parse_schedule(ctx: Context, spec: str, value: str) -> tuple[float | None, str | None]:
    """``every <duration>`` or ``daily <HH:MM>`` into ``(interval, daily_time)``."""
    if spec == "every":
        try:
            return float(parse_duration(value)), None
        except ValueError as error:
            raise UserError("error.invalid_value", detail=str(error)) from error
    if spec == "daily":
        return None, value
    raise UserError("error.usage", usage=ctx.usage())


@command(
    "addtask",
    usage="<every 1h|daily 08:30> <here|chat|@username> <text>",
    description="Send a message on a schedule (at most 10 tasks, every 15 minutes or slower)",
    description_fa="ارسال پیام زمان‌بندی‌شده تکرارشونده (حداکثر ۱۰ کار، هر ۱۵ دقیقه یا کندتر)",
    category=CATEGORY,
    min_args=4,
)
async def addtask_command(ctx: Context) -> None:
    """Create a recurring time-based task."""
    interval, daily = _parse_schedule(ctx, (ctx.args.get(0) or "").lower(), ctx.args.get(1) or "")
    if interval is not None and interval < MIN_TASK_INTERVAL:
        raise UserError("auto.task_interval", minimum=human_duration(MIN_TASK_INTERVAL))
    where = ctx.args.get(2) or ""
    target = ctx.chat_guid if where == "here" else await resolve_chat(ctx, where)
    text = ctx.args.rest(3)
    active = [job for job in await ctx.app.repos.jobs.of_kind(AUTOTASK) if job.enabled]
    if len(active) >= MAX_TASKS:
        raise UserError("auto.too_many", limit=MAX_TASKS)
    try:
        job = await ctx.app.scheduler.add(AUTOTASK, target, {"text": text[:2000]}, interval=interval, daily_time=daily)
    except SchedulerError as error:
        raise UserError("error.invalid_value", detail=str(error)) from error
    except DuplicateError as error:
        raise UserError("error.duplicate") from error
    hint = "" if ctx.app.prefs.get("automation_enabled") else "\n" + ctx.t("auto.master_off_hint", prefix=ctx.prefix)
    await ctx.respond(ctx.t("auto.task_added", id=job.id, schedule=_schedule_text(ctx, job)) + hint)


@command(
    "autotask",
    usage="[on|off <id>]",
    description="List scheduled automation tasks; pause or resume one",
    description_fa="فهرست کارهای خودکار زمان‌بندی‌شده؛ توقف یا ادامه یکی",
    category=CATEGORY,
)
async def autotask_command(ctx: Context) -> None:
    """List, pause or resume tasks."""
    action = (ctx.args.get(0) or "").lower()
    repo = ctx.app.repos.jobs
    if action in ("on", "off"):
        job_id = ctx.args.int(1, minimum=1)
        job = await repo.get(job_id)
        if job is None or job.kind != AUTOTASK:
            raise UserError("error.not_found")
        try:
            await repo.set_enabled(job_id, action == "on")
        except DuplicateError as error:
            raise UserError("error.duplicate") from error
        ctx.app.scheduler.wake()
        state = ctx.t("common.on") if action == "on" else ctx.t("common.off")
        await ctx.respond(ctx.t("auto.rule_toggled", id=job_id, state=state))
        return
    jobs = await repo.of_kind(AUTOTASK)
    lines = [
        f"{'✅' if job.enabled else '⏸'} `#{job.id}` {_schedule_text(ctx, job)} → {short_guid(job.chat_guid)}: "
        f"{truncate(str(job.payload.get('text', '')), 40)}"
        for job in jobs
    ]
    await ctx.respond(ctx.fmt.section(ctx.t("auto.tasks_title", count=len(jobs)), lines or ["-"]))


@command(
    "deltask",
    usage="<id>",
    description="Delete a scheduled automation task",
    description_fa="حذف کار خودکار زمان‌بندی‌شده",
    category=CATEGORY,
    min_args=1,
)
async def deltask_command(ctx: Context) -> None:
    """Cancel a task."""
    job_id = ctx.args.int(0, minimum=1)
    done = await ctx.app.scheduler.cancel(job_id, AUTOTASK)
    await ctx.respond(ctx.t("auto.task_removed", id=job_id) if done else ctx.t("error.not_found"))


@command(
    "remind",
    aliases=["reminder"],
    usage='<when> <text> [--every=1d | --daily=08:30]   (when: 10m, 21:30, "2026-12-31 23:00")',
    description="Personal reminder delivered to Saved Messages (one-off or recurring)",
    description_fa="یادآور شخصی در پیام‌های ذخیره‌شده (یک‌باره یا تکرارشونده)",
    category=CATEGORY,
    min_args=1,
)
async def remind_command(ctx: Context) -> None:
    """Create a reminder."""
    me = ctx.app.client.guid
    if not me:
        raise UserError("error.not_found")
    tz = str(ctx.app.prefs.get("timezone"))
    every = ctx.args.flags.get("every")
    daily = ctx.args.flags.get("daily")
    text = ctx.args.rest(0 if isinstance(daily, str) else 1)
    if not text:
        raise UserError("error.usage", usage=ctx.usage())
    try:
        if isinstance(daily, str):
            job = await ctx.app.scheduler.add(REMINDER, me, {"text": text}, daily_time=daily)
        else:
            run_at = parse_when(ctx.args.get(0) or "", tz)
            interval = float(parse_duration(every)) if isinstance(every, str) else None
            job = await ctx.app.scheduler.add(REMINDER, me, {"text": text}, run_at=run_at, interval=interval)
    except (TimeParseError, SchedulerError, ValueError) as error:
        raise UserError("error.invalid_value", detail=str(error)) from error
    except DuplicateError as error:
        raise UserError("error.duplicate") from error
    await ctx.respond(
        ctx.t("remind.created", id=job.id, time=ctx.when(job.next_run), schedule=_schedule_text(ctx, job))
    )


@command(
    "reminders",
    description="List active reminders",
    description_fa="فهرست یادآورهای فعال",
    category=CATEGORY,
)
async def reminders_command(ctx: Context) -> None:
    """Active reminders, soonest first."""
    jobs = await ctx.app.repos.jobs.active(REMINDER)
    lines = [
        f"`#{job.id}` {ctx.when(job.next_run)} ({_schedule_text(ctx, job)}) — "
        f"{truncate(str(job.payload.get('text')), 40)}"
        for job in jobs
    ]
    await ctx.respond(ctx.fmt.section(ctx.t("remind.title", count=len(jobs)), lines or ["-"]))


@command(
    "cancelreminder",
    aliases=["delreminder"],
    usage="<id>",
    description="Cancel a reminder",
    description_fa="لغو یادآور",
    category=CATEGORY,
    min_args=1,
)
async def cancelreminder_command(ctx: Context) -> None:
    """Cancel by id."""
    job_id = ctx.args.int(0, minimum=1)
    done = await ctx.app.scheduler.cancel(job_id, REMINDER)
    await ctx.respond(ctx.t("remind.cancelled", id=job_id) if done else ctx.t("error.not_found"))
