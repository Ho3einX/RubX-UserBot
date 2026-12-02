"""Database wrapper, migrations, transactions and repositories."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from userbot.core.database import Database, DatabaseError, Migration, load_migrations
from userbot.database.models import GroupSettings
from userbot.database.repo import DuplicateError, Repositories


@pytest.fixture
async def repos() -> Repositories:
    db = Database(":memory:")
    await db.connect()
    await db.migrate()
    yield Repositories(db)
    await db.close()


async def test_migrations_are_idempotent(tmp_path: Path) -> None:
    db = Database(tmp_path / "x.db")
    await db.connect()
    applied = await db.migrate()
    assert applied == [m.version for m in load_migrations()]
    assert await db.migrate() == []
    assert await db.schema_version() == applied[-1]
    counts = await db.table_counts()
    assert "jobs" in counts and "schema_migrations" in counts
    await db.close()
    await db.close()


async def test_transaction_rolls_back() -> None:
    db = Database(":memory:")
    await db.connect()
    await db.execute("CREATE TABLE t (x INTEGER)")
    with pytest.raises(RuntimeError):
        async with db.transaction():
            await db.execute("INSERT INTO t VALUES (1)")
            raise RuntimeError("boom")
    assert await db.fetchval("SELECT COUNT(*) FROM t") == 0
    async with db.transaction():
        await db.execute("INSERT INTO t VALUES (2)")
        async with db.transaction():
            await db.execute("INSERT INTO t VALUES (3)")
    assert await db.fetchval("SELECT SUM(x) FROM t") == 5
    await db.close()


async def test_errors_are_wrapped() -> None:
    db = Database(":memory:")
    with pytest.raises(DatabaseError):
        await db.execute("SELECT 1")
    await db.connect()
    with pytest.raises(DatabaseError):
        await db.execute("SELECT * FROM missing")
    await db.close()


def test_migration_statement_split() -> None:
    migration = Migration(9, "x", "CREATE TABLE a (x TEXT DEFAULT ';');\nCREATE TABLE b (y INT);\n")
    assert len(migration.statements()) == 2
    with pytest.raises(DatabaseError):
        Migration(9, "x", "CREATE TABLE a (x").statements()


async def test_prefs_notes_and_state(repos: Repositories) -> None:
    await repos.prefs.set("language", "en")
    assert (await repos.prefs.all())["language"] == "en"
    assert await repos.prefs.delete("language")
    note = await repos.notes.save("todo", "buy milk")
    assert note.content == "buy milk"
    await repos.notes.save("todo", "buy bread")
    assert (await repos.notes.get("todo")).content == "buy bread"
    assert [n.name for n in await repos.notes.all()] == ["todo"]
    assert await repos.notes.clear() == 1
    await repos.state.set("k", {"a": 1})
    assert await repos.state.get("k") == {"a": 1}
    assert await repos.state.get("missing", 5) == 5


async def test_jobs_dedupe_and_due(repos: Repositories) -> None:
    run_at = time.time() + 100
    job = await repos.jobs.add("message", "u0x", {"text": "hi"}, run_at)
    with pytest.raises(DuplicateError):
        await repos.jobs.add("message", "u0x", {"text": "hi"}, run_at)
    assert await repos.jobs.due(time.time()) == []
    assert [j.id for j in await repos.jobs.due(run_at + 1)] == [job.id]
    assert await repos.jobs.disable(job.id)
    again = await repos.jobs.add("message", "u0x", {"text": "hi"}, run_at)
    assert again.id != job.id


async def test_rules_and_groups(repos: Repositories) -> None:
    rule = await repos.rules.add("reply", "chat", "g0x", "hello", "contains", "hi!")
    with pytest.raises(DuplicateError):
        await repos.rules.add("reply", "chat", "g0x", "hello", "contains", "other")
    assert [r.id for r in await repos.rules.find(kind="reply")] == [rule.id]
    await repos.rules.hit(rule.id)
    assert (await repos.rules.get(rule.id)).hits == 1
    settings = await repos.groups.settings("g0x")
    assert settings.mod_enabled is False
    settings.mod_enabled = True
    settings.locks = ["links"]
    await repos.groups.save_settings("g0x", settings)
    loaded = await repos.groups.settings("g0x")
    assert loaded.mod_enabled and loaded.locks == ["links"]
    assert await repos.groups.add_word("g0x", "bad")
    assert not await repos.groups.add_word("g0x", "bad")
    assert await repos.groups.words("g0x") == ["bad"]
    assert await repos.groups.add_warning("g0x", "u0a", "r", None) == 1
    assert await repos.groups.add_warning("g0x", "u0a", "r", None) == 2
    assert await repos.groups.remove_last_warning("g0x", "u0a")
    assert await repos.groups.warning_count("g0x", "u0a") == 1
    await repos.groups.list_add("g0x", "u0a", "muted", expires_at=time.time() - 1)
    assert not await repos.groups.in_list("g0x", "u0a", "muted")
    assert await repos.groups.purge_expired() == 1


def test_group_settings_json_is_tolerant() -> None:
    assert GroupSettings.from_json("not json").warn_limit == 3
    loaded = GroupSettings.from_json('{"warn_limit": "x", "antilink": true, "unknown": 1}')
    assert loaded.warn_limit == 3 and loaded.antilink is True
    settings = GroupSettings()
    assert settings.set_option("warn_limit", "5") == 5
    with pytest.raises(ValueError):
        settings.set_option("warn_limit", "99")
    with pytest.raises(ValueError):
        settings.set_option("warn_action", "explode")
    with pytest.raises(KeyError):
        settings.set_option("rules", "x")
