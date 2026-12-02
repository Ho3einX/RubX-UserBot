"""Backups, restore, JSON export and import."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from userbot.core.backup import (
    BackupError,
    create_backup,
    export_json,
    import_json,
    list_backups,
    restore_backup,
    validate_backup,
)
from userbot.core.database import Database


@pytest.fixture
async def db(tmp_path: Path) -> Database:
    database = Database(tmp_path / "live.db")
    await database.connect()
    await database.migrate()
    yield database
    await database.close()


async def test_backup_and_restore(db: Database, tmp_path: Path) -> None:
    await db.execute("INSERT INTO notes (name, content, created_at, updated_at) VALUES ('a', 'one', 0, 0)")
    backups = tmp_path / "backups"
    path = await create_backup(db, backups)
    assert await validate_backup(db, path) == await db.schema_version()
    await db.execute("DELETE FROM notes")
    safety = await restore_backup(db, path, backups)
    assert safety.exists()
    assert await db.fetchval("SELECT content FROM notes WHERE name = 'a'") == "one"


async def test_backup_rotation(db: Database, tmp_path: Path) -> None:
    for _ in range(4):
        await create_backup(db, tmp_path / "b", keep=2)
    assert len(list_backups(tmp_path / "b")) == 2


async def test_invalid_backups_are_refused(db: Database, tmp_path: Path) -> None:
    bad = tmp_path / "bad.db"
    bad.write_bytes(b"not a database at all" * 100)
    with pytest.raises(BackupError):
        await validate_backup(db, bad)
    with pytest.raises(BackupError):
        await validate_backup(db, tmp_path / "missing.db")
    other = Database(tmp_path / "other.db")
    await other.connect()
    await other.execute("CREATE TABLE x (y INT)")
    await other.close()
    with pytest.raises(BackupError, match="not a userbot"):
        await validate_backup(db, tmp_path / "other.db")


async def test_export_import_roundtrip(db: Database, tmp_path: Path) -> None:
    await db.execute("INSERT INTO notes (name, content, created_at, updated_at) VALUES ('n', 'سلام', 0, 0)")
    await db.execute("INSERT INTO trusted_plugins (name, sha256, file_name, approved_at) VALUES ('p', 'x', 'p.py', 0)")
    path = await export_json(db, tmp_path / "exports")
    document = json.loads(path.read_text(encoding="utf-8"))
    assert "trusted_plugins" not in document["tables"]
    await db.execute("DELETE FROM notes")
    counts = await import_json(db, path.read_bytes())
    assert counts["notes"] == 1
    assert await db.fetchval("SELECT content FROM notes") == "سلام"


@pytest.mark.parametrize(
    "payload",
    [
        "not json",
        json.dumps({"format": "other"}),
        json.dumps({"format": "rubx-userbot-export", "version": 99, "tables": {}}),
        json.dumps({"format": "rubx-userbot-export", "version": 1, "tables": {"trusted_plugins": []}}),
        json.dumps({"format": "rubx-userbot-export", "version": 1, "tables": {"notes": [{"evil": 1}]}}),
        json.dumps({"format": "rubx-userbot-export", "version": 1, "tables": {"notes": "x"}}),
    ],
)
async def test_import_validation(db: Database, payload: str) -> None:
    with pytest.raises(BackupError):
        await import_json(db, payload)


async def test_import_is_atomic(db: Database) -> None:
    await db.execute("INSERT INTO notes (name, content, created_at, updated_at) VALUES ('keep', 'x', 0, 0)")
    payload = json.dumps(
        {
            "format": "rubx-userbot-export",
            "version": 1,
            "tables": {"notes": [{"name": "a", "content": "1"}, {"name": "a", "content": "2"}]},
        }
    )
    with pytest.raises(BackupError, match="rolled back"):
        await import_json(db, payload)
    assert await db.fetchval("SELECT name FROM notes") == "keep"
