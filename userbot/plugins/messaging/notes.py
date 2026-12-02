"""Notes and scheduled messages."""

from __future__ import annotations

from userbot.core.command import command
from userbot.core.context import Context, UserError
from userbot.core.formatting import truncate
from userbot.core.scheduler import SchedulerError
from userbot.core.timeparse import TimeParseError, parse_when
from userbot.database.repo import DuplicateError

CATEGORY = "messaging"
NOTE_LIMIT = 4000
JOB_KIND = "message"


def _valid_name(name: str) -> str:
    value = name.strip().lower()
    if not value or len(value) > 40 or not all(char.isalnum() or char in "_-" for char in value):
        raise UserError("notes.bad_name")
    return value


@command(
    "note",
    usage="<name> [text] | del <name>",
    description="Save, show or delete a note (text or replied message)",
    description_fa="ذخیره، نمایش یا حذف یادداشت (متن یا پیام ریپلای‌شده)",
    category=CATEGORY,
    min_args=1,
)
async def note_command(ctx: Context) -> None:
    """``.note name text`` saves, ``.note name`` shows, ``.note del name`` deletes."""
    repo = ctx.app.repos.notes
    if ctx.args.get(0) == "del":
        name = _valid_name(ctx.args.get(1) or "")
        deleted = await repo.delete(name)
        await ctx.respond(ctx.t("notes.deleted", name=name) if deleted else ctx.t("error.not_found"))
        return
    name = _valid_name(ctx.args.get(0) or "")
    content = ctx.args.text_after(1)
    if not content and ctx.reply_message_id:
        replied = await ctx.get_reply()
        content = replied.text if replied is not None and isinstance(replied.text, str) else ""
    if not content:
        note = await repo.get(name)
        if note is None:
            raise UserError("error.not_found")
        await ctx.respond(note.content)
        return
    if len(content) > NOTE_LIMIT:
        raise UserError("notes.too_long", limit=NOTE_LIMIT)
    await repo.save(name, content)
    await ctx.respond(ctx.t("notes.saved", name=name))


@command(
    "notes",
    description="List saved notes",
    description_fa="فهرست یادداشت‌ها",
    category=CATEGORY,
)
async def notes_command(ctx: Context) -> None:
    """Note names with a preview."""
    notes = await ctx.app.repos.notes.all()
    lines = [f"`{note.name}` — {truncate(note.content.replace(chr(10), ' '), 40)}" for note in notes]
    await ctx.respond(ctx.fmt.section(ctx.t("notes.title", count=len(notes)), lines or [ctx.t("notes.empty")]))


@command(
    "clear",
    description="Delete every note (asks for confirmation)",
    description_fa="حذف همه یادداشت‌ها (با تایید)",
    category=CATEGORY,
)
async def clear_command(ctx: Context) -> None:
    """Delete all notes after confirmation."""
    count = len(await ctx.app.repos.notes.all())
    if not count:
        await ctx.respond(ctx.t("notes.empty"))
        return

    async def run() -> str:
        removed = await ctx.app.repos.notes.clear()
        return ctx.t("notes.cleared", count=removed)

    await ctx.confirm(ctx.t("notes.clear_review", count=count), run)


@command(
    "schedule",
    usage='<when> <text> | list | del <id>   (when: 10m, 21:30, "2026-12-31 23:00")',
    description="Schedule a message in this chat",
    description_fa="زمان‌بندی ارسال پیام در همین چت",
    category=CATEGORY,
    min_args=1,
)
async def schedule_command(ctx: Context) -> None:
    """Create, list or cancel scheduled messages of this chat."""
    first = ctx.args.get(0)
    scheduler = ctx.app.scheduler
    if first == "list":
        jobs = [job for job in await ctx.app.repos.jobs.active(JOB_KIND) if job.chat_guid == ctx.chat_guid]
        lines = [
            f"`{job.id}` {ctx.when(job.next_run)} — {truncate(str(job.payload.get('text', '')), 40)}" for job in jobs
        ]
        await ctx.respond(ctx.fmt.section(ctx.t("schedule.title", count=len(jobs)), lines or ["-"]))
        return
    if first == "del":
        job_id = ctx.args.int(1, minimum=1)
        done = await scheduler.cancel(job_id, JOB_KIND)
        await ctx.respond(ctx.t("schedule.cancelled", id=job_id) if done else ctx.t("error.not_found"))
        return
    text = ctx.args.rest(1)
    if not text:
        raise UserError("error.usage", usage=ctx.usage())
    try:
        when = parse_when(first or "", str(ctx.app.prefs.get("timezone")))
        job = await scheduler.add(JOB_KIND, ctx.chat_guid, {"text": text}, run_at=when)
    except (TimeParseError, SchedulerError) as error:
        raise UserError("error.invalid_value", detail=str(error)) from error
    except DuplicateError as error:
        raise UserError("error.duplicate") from error
    stamp = ctx.when(job.next_run)
    await ctx.respond(ctx.t("schedule.created", id=job.id, time=stamp))
