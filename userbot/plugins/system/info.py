"""Help, listings and diagnostics commands."""

from __future__ import annotations

import asyncio
import platform
import resource
import sys
import time

import rubx

from userbot import __version__
from userbot.config.permissions import Level
from userbot.core.command import CommandSpec, command
from userbot.core.context import Context
from userbot.core.formatting import code_block, human_bytes, human_duration
from userbot.core.logger import LOG_FILE, tail

CATEGORY = "system"


def _category_title(ctx: Context, category: str) -> str:
    key = f"cat.{category}"
    title = ctx.t(key)
    return category if title == key else title


def _command_line(ctx: Context, spec: CommandSpec) -> str:
    usage = f" {spec.usage}" if spec.usage else ""
    return f"`{ctx.prefix}{spec.name}{usage}` — {spec.describe(ctx.lang)}"


def _visible(ctx: Context, spec: CommandSpec) -> bool:
    override = ctx.app.command_overrides.get(spec.name, {})
    required = Level(override["permission"]) if override.get("permission") is not None else spec.permission
    return ctx.level >= required and not spec.hidden


@command(
    "help",
    aliases=["h", "راهنما"],
    usage="[command|category|search]",
    description="Show commands by category, details of one command, or search",
    description_fa="نمایش دستورها بر اساس دسته، جزئیات یک دستور یا جستجو",
    category=CATEGORY,
    permission=Level.SUDO,
)
async def help_command(ctx: Context) -> None:
    """Category overview, a category, one command, or search results with suggestions."""
    query = (ctx.args.get(0) or "").lower().lstrip("".join(ctx.app.prefixes))
    groups = {
        name: [spec for spec in specs if _visible(ctx, spec)] for name, specs in ctx.app.registry.by_category().items()
    }
    groups = {name: specs for name, specs in groups.items() if specs}
    if not query:
        lines = [f"{_category_title(ctx, name)} (`{name}`): {len(specs)}" for name, specs in groups.items()]
        lines.append("")
        lines.append(ctx.t("help.hint", prefix=ctx.prefix))
        await ctx.respond(ctx.fmt.section(ctx.t("help.title", count=sum(map(len, groups.values()))), lines))
        return
    if query in groups:
        lines = [_command_line(ctx, spec) for spec in groups[query]]
        await ctx.respond(ctx.fmt.section(_category_title(ctx, query), lines))
        return
    spec = ctx.app.registry.resolve(query)
    if spec is not None and _visible(ctx, spec):
        await ctx.respond(_details(ctx, spec))
        return
    found = [item for item in ctx.app.registry.search(query, ctx.lang) if _visible(ctx, item)]
    if found:
        lines = [_command_line(ctx, item) for item in found[:30]]
        await ctx.respond(ctx.fmt.section(ctx.t("help.search", query=query), lines))
        return
    suggestions = ", ".join(f"{ctx.prefix}{name}" for name in ctx.app.registry.suggest(query))
    await ctx.respond(ctx.t("help.none", query=query, suggestions=suggestions or "-"))


def _details(ctx: Context, spec: CommandSpec) -> str:
    override = ctx.app.command_overrides.get(spec.name, {})
    permission = Level(override["permission"]) if override.get("permission") is not None else spec.permission
    types = ", ".join(ctx.t(f"chat.{kind}") for kind in sorted(spec.chat_types)) if spec.chat_types else "*"
    pairs = [
        (ctx.t("help.usage"), f"`{ctx.prefix}{spec.name} {spec.usage}`".replace(" `", "`")),
        (ctx.t("help.aliases"), ", ".join(spec.aliases) or "-"),
        (ctx.t("help.category"), _category_title(ctx, spec.category)),
        (ctx.t("help.permission"), permission.name.lower()),
        (ctx.t("help.chats"), types),
        (ctx.t("help.reply"), ctx.t("common.yes") if spec.requires_reply else ctx.t("common.no")),
        (ctx.t("help.cooldown"), f"{override.get('cooldown') or spec.cooldown:g}s"),
        (ctx.t("help.enabled"), ctx.t("common.yes") if override.get("enabled", 1) else ctx.t("common.no")),
    ]
    return ctx.fmt.section(f"{ctx.prefix}{spec.name}", [spec.describe(ctx.lang), *ctx.fmt.kv(pairs)])


@command(
    "commands",
    aliases=["cmds"],
    usage="[search]",
    description="Compact list of every command, or commands matching a search",
    description_fa="فهرست فشرده همه دستورها یا جستجو در آن‌ها",
    category=CATEGORY,
    permission=Level.SUDO,
)
async def commands_command(ctx: Context) -> None:
    """Every visible command name per category."""
    query = ctx.args.rest()
    specs = ctx.app.registry.search(query, ctx.lang) if query else ctx.app.registry.all()
    groups: dict[str, list[str]] = {}
    for spec in specs:
        if _visible(ctx, spec):
            groups.setdefault(spec.category, []).append(spec.name)
    lines = [f"**{_category_title(ctx, name)}**: " + " ".join(names) for name, names in groups.items()]
    total = sum(len(names) for names in groups.values())
    await ctx.respond(ctx.fmt.section(ctx.t("help.commands", count=total), lines or [ctx.t("error.not_found")]))


@command(
    "ping",
    aliases=["p"],
    description="Measure the round trip to Rubika",
    description_fa="اندازه‌گیری تاخیر ارتباط با روبیکا",
    category=CATEGORY,
)
async def ping_command(ctx: Context) -> None:
    """Round trip of a ``getTime`` call."""
    started = time.perf_counter()
    await ctx.client.call(ctx.api.get_time, idempotent=True)
    elapsed = (time.perf_counter() - started) * 1000
    await ctx.respond(ctx.t("system.pong", ms=f"{elapsed:.0f}"))


@command(
    "uptime",
    description="How long the userbot has been running",
    description_fa="مدت زمان اجرای ربات",
    category=CATEGORY,
)
async def uptime_command(ctx: Context) -> None:
    """Uptime."""
    await ctx.respond(ctx.t("system.uptime", uptime=human_duration(ctx.app.uptime)))


@command(
    "version",
    aliases=["ver"],
    description="Userbot, RubX and Python versions",
    description_fa="نسخه ربات، RubX و پایتون",
    category=CATEGORY,
)
async def version_command(ctx: Context) -> None:
    """Versions."""
    pairs = [
        ("RubX Userbot", __version__),
        ("RubX", rubx.__version__),
        ("Python", platform.python_version()),
        (ctx.t("system.platform"), f"{platform.system()} {platform.machine()}"),
    ]
    await ctx.respond(ctx.fmt.block(ctx.t("system.version_title"), pairs))


@command(
    "info",
    description="About this userbot and the logged-in account",
    description_fa="درباره ربات و حساب متصل",
    category=CATEGORY,
)
async def info_command(ctx: Context) -> None:
    """General information."""
    app = ctx.app
    loaded = sum(1 for item in app.plugins.plugins.values() if item.loaded)
    pairs = [
        (ctx.t("system.account"), f"`{app.client.guid}`"),
        (ctx.t("system.rubika_platform"), ctx.api.platform),
        (ctx.t("system.version"), __version__),
        (ctx.t("system.plugins"), loaded),
        (ctx.t("system.commands"), len(app.registry.commands)),
        (ctx.t("system.prefixes"), " ".join(app.prefixes)),
        (ctx.t("system.language"), app.prefs.get("language")),
        (ctx.t("system.uptime_label"), human_duration(app.uptime)),
        ("GitHub", "https://github.com/Ho3einX/RubX-UserBot"),
    ]
    await ctx.respond(ctx.fmt.block(ctx.t("system.info_title"), pairs))


@command(
    "stats",
    description="Usage statistics: updates, commands, API calls, errors",
    description_fa="آمار استفاده: پیام‌ها، دستورها، درخواست‌ها و خطاها",
    category=CATEGORY,
)
async def stats_command(ctx: Context) -> None:
    """Runtime and persistent counters."""
    app = ctx.app
    totals = await app.repos.commands.totals()
    top = await app.repos.commands.stats(limit=8)
    pairs = [
        (ctx.t("stats.updates"), app.dispatcher.updates),
        (ctx.t("stats.commands_session"), app.dispatcher.commands_run),
        (ctx.t("stats.commands_total"), totals["calls"]),
        (ctx.t("stats.command_errors"), totals["errors"]),
        (ctx.t("stats.api_calls"), app.client.api_calls),
        (ctx.t("stats.api_errors"), app.client.api_errors),
        (ctx.t("stats.retries"), app.client.retries),
        (ctx.t("stats.logged_errors"), len(app.errors.records)),
    ]
    lines = ctx.fmt.kv(pairs)
    if top:
        lines.append("")
        lines.append(ctx.t("stats.top"))
        lines.extend(ctx.fmt.bullets(f"{row['name']}: {row['calls']}" for row in top))
    await ctx.respond(ctx.fmt.section(ctx.t("stats.title"), lines))


@command(
    "status",
    description="Connection, scheduler, tasks and storage status",
    description_fa="وضعیت اتصال، زمان‌بند، کارها و ذخیره‌سازی",
    category=CATEGORY,
)
async def status_command(ctx: Context) -> None:
    """Current state of every component."""
    app = ctx.app
    db_file = app.settings.db_path
    size = db_file.stat().st_size if db_file.is_file() else 0
    yes, no = ctx.t("common.yes"), ctx.t("common.no")
    pairs = [
        (ctx.t("status.connected"), yes if ctx.api.is_connected else no),
        (ctx.t("status.scheduler"), yes if app.scheduler.running else no),
        (ctx.t("status.jobs"), await app.repos.jobs.count_active()),
        (ctx.t("status.tasks"), len(app.tasks)),
        (ctx.t("status.plugins"), sum(1 for item in app.plugins.plugins.values() if item.loaded)),
        (ctx.t("status.handlers"), len(app.events)),
        (ctx.t("status.automation"), yes if app.prefs.get("automation_enabled") else no),
        (ctx.t("status.external"), yes if app.http.enabled else no),
        (ctx.t("status.database"), human_bytes(size)),
        (ctx.t("system.uptime_label"), human_duration(app.uptime)),
    ]
    await ctx.respond(ctx.fmt.block(ctx.t("status.title"), pairs))


async def _loop_lag() -> float:
    started = time.perf_counter()
    await asyncio.sleep(0)
    return (time.perf_counter() - started) * 1000


@command(
    "performance",
    aliases=["perf"],
    description="Timing of commands and handlers, database and memory use",
    description_fa="زمان اجرای دستورها و هندلرها، پایگاه داده و حافظه",
    category=CATEGORY,
)
async def performance_command(ctx: Context) -> None:
    """Slowest commands and handlers, database timing, memory and loop lag."""
    app = ctx.app
    metrics = sorted(app.dispatcher.command_metrics.items(), key=lambda item: item[1].average_ms, reverse=True)
    handlers = sorted(app.dispatcher.event_metrics.items(), key=lambda item: item[1].average_ms, reverse=True)
    peak_kb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    peak = peak_kb if sys.platform == "darwin" else peak_kb * 1024
    db_avg = app.db.total_time / app.db.queries * 1000 if app.db.queries else 0.0
    lines = ctx.fmt.kv(
        [
            (ctx.t("perf.memory"), human_bytes(peak)),
            (ctx.t("perf.loop_lag"), f"{await _loop_lag():.2f} ms"),
            (ctx.t("perf.db"), f"{app.db.queries} / {db_avg:.2f} ms"),
            (ctx.t("perf.cache"), app.cache.stats()["hit_ratio"]),
        ]
    )
    if metrics:
        lines.append(ctx.t("perf.commands"))
        lines.extend(
            ctx.fmt.bullets(
                f"{name}: {m.average_ms:.0f} ms avg, {m.max_ms:.0f} max, {m.calls}x" for name, m in metrics[:8]
            )
        )
    if handlers:
        lines.append(ctx.t("perf.handlers"))
        lines.extend(
            ctx.fmt.bullets(
                f"{name}: {m.average_ms:.1f} ms avg, {m.calls}x, {m.errors} err" for name, m in handlers[:8]
            )
        )
    await ctx.respond(ctx.fmt.section(ctx.t("perf.title"), lines))


@command(
    "health",
    description="Health checks: database, connection, scheduler, error rate, latency",
    description_fa="بررسی سلامت: پایگاه داده، اتصال، زمان‌بند، نرخ خطا و تاخیر",
    category=CATEGORY,
)
async def health_command(ctx: Context) -> None:
    """Runs each check and reports ✅ or ❌."""
    app = ctx.app
    checks: list[tuple[str, bool, str]] = []
    try:
        await app.db.fetchval("SELECT 1")
        checks.append((ctx.t("health.database"), True, ""))
    except Exception as error:
        checks.append((ctx.t("health.database"), False, type(error).__name__))
    checks.append((ctx.t("health.connection"), bool(ctx.api.is_connected), ""))
    checks.append((ctx.t("health.scheduler"), app.scheduler.running, ""))
    recent = app.errors.since(3600)
    checks.append((ctx.t("health.errors"), recent < 20, str(recent)))
    try:
        started = time.perf_counter()
        await asyncio.wait_for(ctx.client.call(ctx.api.get_time, idempotent=True), 15)
        checks.append((ctx.t("health.latency"), True, f"{(time.perf_counter() - started) * 1000:.0f} ms"))
    except Exception as error:
        checks.append((ctx.t("health.latency"), False, type(error).__name__))
    lines = [f"{'✅' if ok else '❌'} {name}" + (f" ({detail})" if detail else "") for name, ok, detail in checks]
    await ctx.respond(ctx.fmt.section(ctx.t("health.title"), lines))


@command(
    "logs",
    usage="[lines]",
    description="Show the newest log lines (secrets redacted)",
    description_fa="نمایش آخرین خطوط لاگ (بدون اطلاعات محرمانه)",
    category=CATEGORY,
)
async def logs_command(ctx: Context) -> None:
    """Tail of the log file."""
    count = ctx.args.int(0, default=20, minimum=1, maximum=60)
    lines = await asyncio.to_thread(tail, ctx.app.settings.log_dir / LOG_FILE, count)
    if not lines:
        await ctx.respond(ctx.t("logs.empty"))
        return
    text = "\n".join(line[:300] for line in lines)
    await ctx.respond(code_block(text[-3500:]))


@command(
    "errors",
    usage="[clear]",
    description="Recent errors with their ids",
    description_fa="خطاهای اخیر با شناسه",
    category=CATEGORY,
)
async def errors_command(ctx: Context) -> None:
    """List or clear tracked errors."""
    if ctx.args.get(0) == "clear":
        ctx.app.errors.clear()
        await ctx.respond(ctx.t("errors.cleared"))
        return
    records = ctx.app.errors.recent(10)
    if not records:
        await ctx.respond(ctx.t("errors.none"))
        return
    lines = [
        f"#{item.id} {ctx.when(item.time, '%H:%M:%S')} {item.logger}: "
        f"{item.message[:120]}" + (f" [{item.exc_type}]" if item.exc_type else "")
        for item in records
    ]
    await ctx.respond(ctx.fmt.section(ctx.t("errors.title", count=len(ctx.app.errors.records)), lines))


@command(
    "tasks",
    usage="",
    description="Running background tasks and scheduled jobs",
    description_fa="کارهای پس‌زمینه در حال اجرا و کارهای زمان‌بندی‌شده",
    category=CATEGORY,
)
async def tasks_command(ctx: Context) -> None:
    """Background tasks then scheduled jobs."""
    app = ctx.app
    running = [record for record in app.tasks.running() if record.name != "scheduler"]
    lines = [ctx.t("tasks.running", count=len(running))]
    lines.extend(
        ctx.fmt.bullets(
            f"`{record.id}` {record.name} ({record.owner}, {human_duration(record.age)})" for record in running
        )
    )
    jobs = await app.repos.jobs.active()
    lines.append(ctx.t("tasks.jobs", count=len(jobs)))
    for job in jobs[:20]:
        when = ctx.when(job.next_run)
        schedule = (
            f" ⟳{human_duration(job.interval)}" if job.interval else f" ⟳{job.daily_time}" if job.daily_time else ""
        )
        lines.append(f"• `job {job.id}` {job.kind} → {when}{schedule}")
    lines.append(ctx.t("tasks.hint", prefix=ctx.prefix))
    await ctx.respond(ctx.fmt.section(ctx.t("tasks.title"), lines))


@command(
    "cancel",
    usage="<task id> | job <id>",
    description="Cancel a background task or a scheduled job",
    description_fa="لغو یک کار پس‌زمینه یا کار زمان‌بندی‌شده",
    category=CATEGORY,
    min_args=1,
)
async def cancel_command(ctx: Context) -> None:
    """Cancel by id."""
    if ctx.args.get(0) == "job":
        job_id = ctx.args.int(1, minimum=1)
        done = await ctx.app.scheduler.cancel(job_id)
    else:
        task_id = ctx.args.int(0, minimum=1)
        record = ctx.app.tasks.get(task_id)
        done = record is not None and record.owner != "core" and ctx.app.tasks.cancel(task_id)
    await ctx.respond(ctx.t("cancel.done") if done else ctx.t("error.not_found"))
