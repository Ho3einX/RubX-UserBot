"""Database backups (SQLite backup API) and JSON export/import with validation."""

from __future__ import annotations

import asyncio
import json
import sqlite3
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from userbot.core.database import DatabaseError

if TYPE_CHECKING:
    from userbot.core.database import Database

__all__ = [
    "EXPORT_FORMAT",
    "EXPORT_TABLES",
    "BackupError",
    "create_backup",
    "export_json",
    "import_json",
    "list_backups",
    "restore_backup",
    "validate_backup",
]

EXPORT_FORMAT = "rubx-userbot-export"
EXPORT_VERSION = 1
EXPORT_TABLES = (
    "prefs",
    "command_config",
    "plugin_config",
    "sudo_users",
    "notes",
    "jobs",
    "automation_rules",
    "group_settings",
    "mod_words",
    "link_rules",
    "user_lists",
    "warnings",
)
KEEP_BACKUPS = 10
MAX_IMPORT_ROWS = 50_000


class BackupError(Exception):
    """A backup, restore, export or import failed validation."""


def _stamp() -> str:
    return time.strftime("%Y%m%d-%H%M%S")


def list_backups(directory: Path) -> list[Path]:
    """Backup files, newest first."""
    if not directory.is_dir():
        return []
    return sorted(directory.glob("userbot-*.db"), key=lambda path: path.stat().st_mtime, reverse=True)


async def create_backup(db: Database, directory: Path, keep: int = KEEP_BACKUPS) -> Path:
    """Write a consistent backup and keep only the newest ``keep`` backups."""
    target = directory / f"userbot-{_stamp()}-{int(time.time() * 1000) % 1000:03d}.db"
    await db.backup_to(target)
    for old in list_backups(directory)[keep:]:
        old.unlink(missing_ok=True)
    return target


def _check_file(path: Path, current_version: int) -> int:
    if not path.is_file():
        raise BackupError("backup file not found")
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    except sqlite3.Error as error:
        raise BackupError(f"cannot open backup: {error}") from error
    try:
        result = conn.execute("PRAGMA integrity_check").fetchone()
        if not result or result[0] != "ok":
            raise BackupError("backup failed the integrity check")
        try:
            version = conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0] or 0
        except sqlite3.Error:
            raise BackupError("not a userbot database") from None
    except sqlite3.DatabaseError as error:
        raise BackupError(f"invalid backup: {error}") from error
    finally:
        conn.close()
    if version > current_version:
        raise BackupError("backup comes from a newer version")
    return int(version)


async def validate_backup(db: Database, path: Path) -> int:
    """Check integrity and schema of a backup file; returns its schema version."""
    return await asyncio.to_thread(_check_file, path, await db.schema_version())


async def restore_backup(db: Database, path: Path, safety_dir: Path) -> Path:
    """Restore ``path`` into the live database after validating it.

    A safety backup of the current state is written first and returned.
    """
    await validate_backup(db, path)
    safety = await create_backup(db, safety_dir)
    try:
        await db.restore_from(path)
        await db.migrate()
    except DatabaseError as error:
        await db.restore_from(safety)
        raise BackupError(f"restore failed and was rolled back: {error}") from error
    return safety


async def export_json(db: Database, directory: Path) -> Path:
    """Export configuration and user data (not statistics, logs or plugin trust) to JSON."""
    tables: dict[str, list[dict[str, Any]]] = {}
    for table in EXPORT_TABLES:
        tables[table] = await db.fetchall(f'SELECT * FROM "{table}"')
    document = {
        "format": EXPORT_FORMAT,
        "version": EXPORT_VERSION,
        "schema": await db.schema_version(),
        "exported_at": time.time(),
        "tables": tables,
    }
    target = directory / f"export-{_stamp()}.json"
    await asyncio.to_thread(directory.mkdir, parents=True, exist_ok=True)
    data = json.dumps(document, ensure_ascii=False, indent=1)
    await asyncio.to_thread(target.write_text, data, "utf-8")
    return target


async def _columns(db: Database, table: str) -> set[str]:
    rows = await db.fetchall(f'PRAGMA table_info("{table}")')
    return {row["name"] for row in rows}


def _parse_document(data: bytes | str) -> dict[str, list[dict[str, Any]]]:
    try:
        document = json.loads(data)
    except (ValueError, UnicodeDecodeError) as error:
        raise BackupError("export is not valid JSON") from error
    if not isinstance(document, dict) or document.get("format") != EXPORT_FORMAT:
        raise BackupError("not a userbot export")
    if document.get("version") != EXPORT_VERSION:
        raise BackupError("unsupported export version")
    tables = document.get("tables")
    if not isinstance(tables, dict):
        raise BackupError("export has no tables")
    total = 0
    for name, rows in tables.items():
        if name not in EXPORT_TABLES:
            raise BackupError(f"unexpected table {name!r}")
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            raise BackupError(f"table {name!r} is malformed")
        total += len(rows)
    if total > MAX_IMPORT_ROWS:
        raise BackupError("export is too large")
    return tables


async def import_json(db: Database, data: bytes | str) -> dict[str, int]:
    """Replace the exported tables with the content of an export, atomically.

    Returns:
        Rows imported per table.
    """
    tables = _parse_document(data)
    columns = {name: await _columns(db, name) for name in tables}
    for name, rows in tables.items():
        for row in rows:
            unknown = set(row) - columns[name]
            if unknown:
                raise BackupError(f"table {name!r} has unknown columns: {', '.join(sorted(unknown))}")
    counts: dict[str, int] = {}
    try:
        async with db.transaction():
            for name, rows in tables.items():
                await db.execute(f'DELETE FROM "{name}"')
                for row in rows:
                    keys = list(row)
                    placeholders = ", ".join("?" for _ in keys)
                    quoted = ", ".join(f'"{key}"' for key in keys)
                    await db.execute(
                        f'INSERT INTO "{name}" ({quoted}) VALUES ({placeholders})', [row[key] for key in keys]
                    )
                counts[name] = len(rows)
    except DatabaseError as error:
        raise BackupError(f"import failed and was rolled back: {error}") from error
    return counts
