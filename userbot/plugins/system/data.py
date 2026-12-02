"""Backup, restore, export, import and cleanup commands."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path

from userbot.core.backup import BackupError, create_backup, export_json, import_json, list_backups, restore_backup
from userbot.core.command import command
from userbot.core.context import Context, UserError
from userbot.core.formatting import human_bytes
from userbot.core.helpers import download_media

CATEGORY = "system"
SAVED_MESSAGES = "me"


async def _send_to_saved(ctx: Context, path: Path) -> None:
    """Upload a file to Saved Messages (the account's own cloud chat)."""
    await ctx.client.throttle()
    await ctx.client.call(ctx.api.send_document, SAVED_MESSAGES, str(path), caption=path.name)


@command(
    "backup",
    usage="[--send]",
    description="Back up the database (optionally to Saved Messages)",
    description_fa="پشتیبان‌گیری از پایگاه داده (اختیاری: ارسال به پیام‌های ذخیره‌شده)",
    category=CATEGORY,
)
async def backup_command(ctx: Context) -> None:
    """Consistent SQLite backup in ``storage/backups``."""
    path = await create_backup(ctx.app.db, ctx.app.settings.backups_dir)
    if ctx.args.flag("send"):
        await _send_to_saved(ctx, path)
    await ctx.respond(ctx.t("backup.done", name=path.name, size=human_bytes(path.stat().st_size)))


@command(
    "restore",
    usage="[backup name]",
    description="List backups, or restore one after confirmation",
    description_fa="فهرست پشتیبان‌ها یا بازیابی یکی پس از تایید",
    category=CATEGORY,
)
async def restore_command(ctx: Context) -> None:
    """Restore a validated backup; the current state is backed up first."""
    directory = ctx.app.settings.backups_dir
    backups = list_backups(directory)
    name = ctx.args.get(0)
    if name is None:
        lines = [f"`{path.name}` {human_bytes(path.stat().st_size)}" for path in backups[:15]]
        await ctx.respond(ctx.fmt.section(ctx.t("restore.title"), lines or [ctx.t("restore.none")]))
        return
    path = next((item for item in backups if item.name == name), None)
    if path is None:
        raise UserError("error.file_not_found", name=name)

    async def run() -> str:
        try:
            safety = await restore_backup(ctx.app.db, path, directory)
        except BackupError as error:
            return ctx.t("restore.failed", error=str(error))
        await _reload_state(ctx)
        return ctx.t("restore.done", name=path.name, safety=safety.name)

    await ctx.confirm(ctx.t("restore.review", name=path.name), run)


async def _reload_state(ctx: Context) -> None:
    """Re-read everything cached from the database after a restore or import."""
    app = ctx.app
    await app.prefs.load()
    app.apply_prefs()
    await app.reload_overrides()
    await app.permissions.load(app.repos.sudo)
    app.cache.invalidate()
    app.scheduler.wake()


@command(
    "export",
    usage="[--send]",
    description="Export settings and data to JSON",
    description_fa="خروجی گرفتن از تنظیمات و داده‌ها به JSON",
    category=CATEGORY,
)
async def export_command(ctx: Context) -> None:
    """JSON export (no statistics, logs or plugin approvals)."""
    path = await export_json(ctx.app.db, ctx.app.settings.backups_dir)
    if ctx.args.flag("send"):
        await _send_to_saved(ctx, path)
    await ctx.respond(ctx.t("export.done", name=path.name, size=human_bytes(path.stat().st_size)))


@command(
    "import",
    usage="(reply to an export .json)",
    description="Import an export after validation and confirmation",
    description_fa="وارد کردن خروجی پس از اعتبارسنجی و تایید",
    category=CATEGORY,
    requires_reply=True,
)
async def import_command(ctx: Context) -> None:
    """Validate, back up, and replace data from an export file."""
    replied = await ctx.require_reply()
    data, info = await download_media(ctx, replied, progress=False)
    if not str(info.get("file_name") or "").endswith(".json"):
        raise UserError("import.not_json")

    async def run() -> str:
        await create_backup(ctx.app.db, ctx.app.settings.backups_dir)
        try:
            counts = await import_json(ctx.app.db, data)
        except BackupError as error:
            return ctx.t("import.failed", error=str(error))
        await _reload_state(ctx)
        return ctx.t("import.done", rows=sum(counts.values()), tables=len(counts))

    await ctx.confirm(ctx.t("import.review", name=info.get("file_name")), run)


def _clean_dir(directory: Path, cutoff: float) -> tuple[int, int]:
    removed = 0
    freed = 0
    if not directory.is_dir():
        return 0, 0
    for path in directory.rglob("*"):
        if path.is_file() and path.name != ".gitkeep" and path.stat().st_mtime < cutoff:
            freed += path.stat().st_size
            path.unlink(missing_ok=True)
            removed += 1
    return removed, freed


@command(
    "cleanup",
    usage="[days]",
    description="Delete old downloads, cache files, finished jobs and old logs",
    description_fa="حذف دانلودها، فایل‌های موقت، کارهای تمام‌شده و لاگ‌های قدیمی",
    category=CATEGORY,
)
async def cleanup_command(ctx: Context) -> None:
    """Remove files older than ``days`` (7 by default) after confirmation."""
    days = ctx.args.int(0, default=7, minimum=0, maximum=3650)
    app = ctx.app

    async def run() -> str:
        cutoff = time.time() - days * 86400
        files = 0
        freed = 0
        for directory in (app.settings.downloads_dir, app.settings.cache_dir):
            count, size = await asyncio.to_thread(_clean_dir, directory, cutoff)
            files += count
            freed += size
        jobs = await app.repos.jobs.purge_finished(time.time() - 30 * 86400)
        logs = await app.repos.groups.prune_logs(time.time() - 90 * 86400)
        expired = await app.repos.groups.purge_expired()
        app.cache.invalidate()
        return ctx.t("cleanup.done", files=files, size=human_bytes(freed), jobs=jobs, logs=logs + expired)

    await ctx.confirm(ctx.t("cleanup.review", days=days), run)
