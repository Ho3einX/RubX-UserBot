"""Asynchronous access to the SQLite database.

The standard :mod:`sqlite3` module runs on one dedicated worker thread, so
database work never blocks the event loop and every statement is serialised.
Statements outside a transaction run in autocommit mode; :meth:`Database.transaction`
groups several statements atomically. Schema changes are applied by numbered
SQL migrations from ``userbot/database/migrations``.
"""

from __future__ import annotations

import asyncio
import contextvars
import logging
import re
import sqlite3
import time
from collections.abc import AsyncIterator, Callable, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from functools import partial
from pathlib import Path
from typing import Any, TypeVar

__all__ = ["MIGRATIONS_DIR", "Database", "DatabaseError", "Migration", "load_migrations"]

logger = logging.getLogger(__name__)

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "database" / "migrations"
_MIGRATION_NAME = re.compile(r"^(\d{4})_([a-z0-9_]+)\.sql$")

T = TypeVar("T")
Row = dict[str, Any]
Params = Sequence[Any] | dict[str, Any]

_in_transaction: contextvars.ContextVar[bool] = contextvars.ContextVar("userbot_db_tx", default=False)


class DatabaseError(Exception):
    """A database operation failed or the database is not open."""


class Migration:
    """One numbered schema migration."""

    def __init__(self, version: int, name: str, sql: str) -> None:
        self.version = version
        self.name = name
        self.sql = sql

    def statements(self) -> list[str]:
        """Split the script into complete statements."""
        statements: list[str] = []
        buffer = ""
        for line in self.sql.splitlines(keepends=True):
            buffer += line
            if sqlite3.complete_statement(buffer):
                if buffer.strip():
                    statements.append(buffer.strip())
                buffer = ""
        if buffer.strip():
            raise DatabaseError(f"migration {self.version} has an incomplete statement")
        return statements


def load_migrations(directory: Path = MIGRATIONS_DIR) -> list[Migration]:
    """Read every ``NNNN_name.sql`` file of ``directory`` in version order.

    Raises:
        DatabaseError: Two migrations share a version number.
    """
    migrations: dict[int, Migration] = {}
    for path in sorted(directory.glob("*.sql")):
        match = _MIGRATION_NAME.match(path.name)
        if not match:
            continue
        version = int(match.group(1))
        if version in migrations:
            raise DatabaseError(f"duplicate migration version {version}")
        migrations[version] = Migration(version, match.group(2), path.read_text(encoding="utf-8"))
    return [migrations[key] for key in sorted(migrations)]


class Database:
    """A single SQLite connection used from one worker thread.

    Args:
        path: Database file, or ``":memory:"`` for tests.
    """

    def __init__(self, path: Path | str) -> None:
        self.path = str(path)
        self._conn: sqlite3.Connection | None = None
        self._executor: ThreadPoolExecutor | None = None
        self._lock = asyncio.Lock()
        self.queries = 0
        self.total_time = 0.0

    @property
    def is_open(self) -> bool:
        """Whether the connection is open."""
        return self._conn is not None

    async def connect(self) -> None:
        """Open the connection (idempotent)."""
        if self._conn is not None:
            return
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="userbot-db")
        self._conn = await self._submit(self._open)

    def _open(self) -> sqlite3.Connection:
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path, isolation_level=None, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 5000")
        if self.path != ":memory:":
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA synchronous = NORMAL")
        return conn

    async def close(self) -> None:
        """Close the connection and stop the worker thread (idempotent)."""
        if self._conn is None:
            return
        conn = self._conn
        await self._submit(conn.close)
        self._conn = None
        if self._executor is not None:
            self._executor.shutdown(wait=True)
            self._executor = None

    async def _submit(self, func: Callable[..., T], *args: Any) -> T:
        if self._executor is None:
            raise DatabaseError("database is not open")
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(self._executor, partial(func, *args))

    def _connection(self) -> sqlite3.Connection:
        if self._conn is None:
            raise DatabaseError("database is not open")
        return self._conn

    async def _run(self, func: Callable[[sqlite3.Connection], T]) -> T:
        """Run ``func(connection)`` on the worker, serialised with other calls."""
        conn = self._connection()
        started = time.perf_counter()
        try:
            if _in_transaction.get():
                return await self._submit(func, conn)
            async with self._lock:
                return await self._submit(func, conn)
        except sqlite3.Error as error:
            raise DatabaseError(str(error)) from error
        finally:
            self.queries += 1
            self.total_time += time.perf_counter() - started

    async def execute(self, sql: str, params: Params = ()) -> int:
        """Execute one statement; returns ``lastrowid`` for inserts, else the row count."""

        def work(conn: sqlite3.Connection) -> int:
            cursor = conn.execute(sql, params)
            if sql.lstrip().upper().startswith("INSERT"):
                return int(cursor.lastrowid or 0)
            return int(cursor.rowcount)

        return await self._run(work)

    async def executemany(self, sql: str, rows: Iterable[Params]) -> int:
        """Execute one statement for many parameter sets; returns the total row count."""
        items = list(rows)

        def work(conn: sqlite3.Connection) -> int:
            return int(conn.executemany(sql, items).rowcount)

        return await self._run(work)

    async def fetchall(self, sql: str, params: Params = ()) -> list[Row]:
        """Return every row as a dictionary."""

        def work(conn: sqlite3.Connection) -> list[Row]:
            return [dict(row) for row in conn.execute(sql, params).fetchall()]

        return await self._run(work)

    async def fetchone(self, sql: str, params: Params = ()) -> Row | None:
        """Return the first row as a dictionary, or ``None``."""

        def work(conn: sqlite3.Connection) -> Row | None:
            row = conn.execute(sql, params).fetchone()
            return dict(row) if row is not None else None

        return await self._run(work)

    async def fetchval(self, sql: str, params: Params = (), default: Any = None) -> Any:
        """Return the first column of the first row, or ``default``."""
        row = await self.fetchone(sql, params)
        if row is None:
            return default
        return next(iter(row.values()))

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[Database]:
        """Run the statements of the ``async with`` body atomically.

        Nested use joins the outer transaction.
        """
        if _in_transaction.get():
            yield self
            return
        conn = self._connection()
        async with self._lock:
            token = _in_transaction.set(True)
            try:
                await self._submit(conn.execute, "BEGIN IMMEDIATE")
                try:
                    yield self
                except BaseException:
                    await self._submit(conn.execute, "ROLLBACK")
                    raise
                await self._submit(conn.execute, "COMMIT")
            finally:
                _in_transaction.reset(token)

    async def migrate(self, migrations: list[Migration] | None = None) -> list[int]:
        """Apply pending migrations in order; returns the versions applied."""
        items = load_migrations() if migrations is None else migrations
        await self.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            "version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at REAL NOT NULL)"
        )
        applied = {row["version"] for row in await self.fetchall("SELECT version FROM schema_migrations")}
        done: list[int] = []
        for migration in items:
            if migration.version in applied:
                continue
            async with self.transaction():
                for statement in migration.statements():
                    await self.execute(statement)
                await self.execute(
                    "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
                    (migration.version, migration.name, time.time()),
                )
            logger.info("Applied migration %04d_%s", migration.version, migration.name)
            done.append(migration.version)
        return done

    async def schema_version(self) -> int:
        """Highest applied migration version, 0 when none."""
        return int(await self.fetchval("SELECT COALESCE(MAX(version), 0) FROM schema_migrations", default=0))

    async def backup_to(self, target: Path) -> None:
        """Write a consistent copy of the database to ``target`` with the SQLite backup API."""

        def work(conn: sqlite3.Connection) -> None:
            target.parent.mkdir(parents=True, exist_ok=True)
            destination = sqlite3.connect(str(target))
            try:
                conn.backup(destination)
            finally:
                destination.close()

        await self._run(work)

    async def restore_from(self, source: Path) -> None:
        """Replace the live database content with the content of ``source``."""

        def work(conn: sqlite3.Connection) -> None:
            origin = sqlite3.connect(str(source))
            try:
                origin.backup(conn)
            finally:
                origin.close()

        await self._run(work)

    async def table_counts(self) -> dict[str, int]:
        """Row count of every user table."""
        tables = await self.fetchall(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )
        counts: dict[str, int] = {}
        for table in tables:
            name = table["name"]
            counts[name] = int(await self.fetchval(f'SELECT COUNT(*) FROM "{name}"', default=0))
        return counts
