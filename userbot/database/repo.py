"""Repositories: the only place SQL for application data is written.

Each repository wraps one area of the schema and returns typed records from
:mod:`userbot.database.models`. Every method is a coroutine that runs on the
database worker thread.
"""

from __future__ import annotations

import hashlib
import json
import time
from typing import Any

from userbot.core.database import Database, DatabaseError
from userbot.database.models import GroupSettings, Job, MemberWarning, ModLog, Note, Report, Rule

__all__ = [
    "CommandRepo",
    "DuplicateError",
    "GroupRepo",
    "JobRepo",
    "NoteRepo",
    "PluginRepo",
    "PrefRepo",
    "Repositories",
    "RuleRepo",
    "StateRepo",
    "SudoRepo",
    "job_dedupe_key",
]


class DuplicateError(Exception):
    """An equivalent record already exists."""


def _now() -> float:
    return time.time()


class PrefRepo:
    """Runtime preferences stored as JSON values."""

    def __init__(self, db: Database) -> None:
        self.db = db

    async def all(self) -> dict[str, Any]:
        """Every stored preference."""
        rows = await self.db.fetchall("SELECT key, value FROM prefs")
        return {row["key"]: json.loads(row["value"]) for row in rows}

    async def set(self, key: str, value: Any) -> None:
        """Store one preference."""
        await self.db.execute(
            "INSERT INTO prefs (key, value, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
            (key, json.dumps(value, ensure_ascii=False), _now()),
        )

    async def delete(self, key: str) -> bool:
        """Remove a stored preference so its default applies again."""
        return await self.db.execute("DELETE FROM prefs WHERE key = ?", (key,)) > 0


class StateRepo:
    """Small pieces of application state (last start, restart markers)."""

    def __init__(self, db: Database) -> None:
        self.db = db

    async def get(self, key: str, default: Any = None) -> Any:
        """Read a state value."""
        value = await self.db.fetchval("SELECT value FROM app_state WHERE key = ?", (key,))
        return default if value is None else json.loads(value)

    async def set(self, key: str, value: Any) -> None:
        """Write a state value."""
        await self.db.execute(
            "INSERT INTO app_state (key, value, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
            (key, json.dumps(value, ensure_ascii=False), _now()),
        )

    async def delete(self, key: str) -> None:
        """Remove a state value."""
        await self.db.execute("DELETE FROM app_state WHERE key = ?", (key,))


class CommandRepo:
    """Per-command overrides and execution statistics."""

    def __init__(self, db: Database) -> None:
        self.db = db

    async def overrides(self) -> dict[str, dict[str, Any]]:
        """Every command override keyed by command name."""
        rows = await self.db.fetchall("SELECT name, enabled, permission, cooldown FROM command_config")
        return {row["name"]: row for row in rows}

    async def set_override(
        self,
        name: str,
        *,
        enabled: bool | None = None,
        permission: int | None = None,
        cooldown: float | None = None,
    ) -> None:
        """Update the given fields of a command override, creating it if needed."""
        current = await self.db.fetchone(
            "SELECT enabled, permission, cooldown FROM command_config WHERE name = ?", (name,)
        )
        merged = current or {"enabled": 1, "permission": None, "cooldown": None}
        if enabled is not None:
            merged["enabled"] = int(enabled)
        if permission is not None:
            merged["permission"] = permission
        if cooldown is not None:
            merged["cooldown"] = cooldown
        await self.db.execute(
            "INSERT INTO command_config (name, enabled, permission, cooldown, updated_at) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(name) DO UPDATE SET enabled = excluded.enabled, permission = excluded.permission, "
            "cooldown = excluded.cooldown, updated_at = excluded.updated_at",
            (name, merged["enabled"], merged["permission"], merged["cooldown"], _now()),
        )

    async def record(self, name: str, elapsed_ms: float, failed: bool) -> None:
        """Add one execution to the statistics of ``name``."""
        await self.db.execute(
            "INSERT INTO command_stats (name, calls, errors, total_ms, last_used) VALUES (?, 1, ?, ?, ?) "
            "ON CONFLICT(name) DO UPDATE SET calls = calls + 1, errors = errors + excluded.errors, "
            "total_ms = total_ms + excluded.total_ms, last_used = excluded.last_used",
            (name, int(failed), elapsed_ms, _now()),
        )

    async def stats(self, limit: int = 20) -> list[dict[str, Any]]:
        """Most used commands first."""
        return await self.db.fetchall(
            "SELECT name, calls, errors, total_ms, last_used FROM command_stats ORDER BY calls DESC, name LIMIT ?",
            (limit,),
        )

    async def totals(self) -> dict[str, Any]:
        """Total calls and errors across commands."""
        row = await self.db.fetchone(
            "SELECT COALESCE(SUM(calls), 0) AS calls, COALESCE(SUM(errors), 0) AS errors FROM command_stats"
        )
        return row or {"calls": 0, "errors": 0}


class PluginRepo:
    """Plugin enable flags, plugin configuration and the third-party trust store."""

    def __init__(self, db: Database) -> None:
        self.db = db

    async def states(self) -> dict[str, bool]:
        """Enabled flag of every plugin that has a stored state."""
        rows = await self.db.fetchall("SELECT name, enabled FROM plugin_config")
        return {row["name"]: bool(row["enabled"]) for row in rows}

    async def set_enabled(self, name: str, enabled: bool) -> None:
        """Persist whether ``name`` loads at start-up."""
        await self.db.execute(
            "INSERT INTO plugin_config (name, enabled, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(name) DO UPDATE SET enabled = excluded.enabled, updated_at = excluded.updated_at",
            (name, int(enabled), _now()),
        )

    async def get_config(self, name: str) -> dict[str, Any]:
        """Stored configuration of a plugin."""
        value = await self.db.fetchval("SELECT config FROM plugin_config WHERE name = ?", (name,))
        data = json.loads(value) if value else {}
        return data if isinstance(data, dict) else {}

    async def set_config(self, name: str, config: dict[str, Any]) -> None:
        """Replace the configuration of a plugin."""
        await self.db.execute(
            "INSERT INTO plugin_config (name, enabled, config, updated_at) VALUES (?, 1, ?, ?) "
            "ON CONFLICT(name) DO UPDATE SET config = excluded.config, updated_at = excluded.updated_at",
            (name, json.dumps(config, ensure_ascii=False), _now()),
        )

    async def trusted(self) -> dict[str, dict[str, Any]]:
        """Approved third-party plugins keyed by name."""
        rows = await self.db.fetchall("SELECT name, sha256, file_name, approved_at FROM trusted_plugins")
        return {row["name"]: row for row in rows}

    async def trust(self, name: str, sha256: str, file_name: str) -> None:
        """Record the owner's approval of an exact plugin file."""
        await self.db.execute(
            "INSERT INTO trusted_plugins (name, sha256, file_name, approved_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(name) DO UPDATE SET sha256 = excluded.sha256, file_name = excluded.file_name, "
            "approved_at = excluded.approved_at",
            (name, sha256, file_name, _now()),
        )

    async def untrust(self, name: str) -> bool:
        """Remove a plugin from the trust store."""
        return await self.db.execute("DELETE FROM trusted_plugins WHERE name = ?", (name,)) > 0


class SudoRepo:
    """Accounts the owner granted elevated permissions."""

    def __init__(self, db: Database) -> None:
        self.db = db

    async def all(self) -> dict[str, int]:
        """Level of every sudo user."""
        rows = await self.db.fetchall("SELECT user_guid, level FROM sudo_users ORDER BY added_at")
        return {row["user_guid"]: int(row["level"]) for row in rows}

    async def add(self, user_guid: str, level: int) -> None:
        """Grant ``level`` to ``user_guid``."""
        await self.db.execute(
            "INSERT INTO sudo_users (user_guid, level, added_at) VALUES (?, ?, ?) "
            "ON CONFLICT(user_guid) DO UPDATE SET level = excluded.level",
            (user_guid, level, _now()),
        )

    async def remove(self, user_guid: str) -> bool:
        """Revoke a grant."""
        return await self.db.execute("DELETE FROM sudo_users WHERE user_guid = ?", (user_guid,)) > 0


class NoteRepo:
    """Named notes."""

    def __init__(self, db: Database) -> None:
        self.db = db

    async def save(self, name: str, content: str) -> Note:
        """Create or replace a note."""
        now = _now()
        await self.db.execute(
            "INSERT INTO notes (name, content, created_at, updated_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(name) DO UPDATE SET content = excluded.content, updated_at = excluded.updated_at",
            (name, content, now, now),
        )
        note = await self.get(name)
        if note is None:
            raise DatabaseError("note was not stored")
        return note

    async def get(self, name: str) -> Note | None:
        """Read a note by name."""
        row = await self.db.fetchone("SELECT * FROM notes WHERE name = ?", (name,))
        return Note(**row) if row else None

    async def all(self) -> list[Note]:
        """Every note, by name."""
        return [Note(**row) for row in await self.db.fetchall("SELECT * FROM notes ORDER BY name")]

    async def delete(self, name: str) -> bool:
        """Delete one note."""
        return await self.db.execute("DELETE FROM notes WHERE name = ?", (name,)) > 0

    async def clear(self) -> int:
        """Delete every note; returns how many were removed."""
        return await self.db.execute("DELETE FROM notes")


def job_dedupe_key(
    kind: str, chat_guid: str, payload: dict[str, Any], run_at: float, interval: float | None, daily: str | None
) -> str:
    """Stable identity of a job, used to refuse duplicates."""
    schedule = f"interval:{interval}" if interval else f"daily:{daily}" if daily else f"at:{int(run_at)}"
    material = json.dumps([kind, chat_guid, payload, schedule], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


class JobRepo:
    """Scheduled jobs."""

    def __init__(self, db: Database) -> None:
        self.db = db

    async def add(
        self,
        kind: str,
        chat_guid: str,
        payload: dict[str, Any],
        next_run: float,
        interval: float | None = None,
        daily_time: str | None = None,
    ) -> Job:
        """Insert a job.

        Raises:
            DuplicateError: An enabled job with the same kind, chat, payload and schedule exists.
        """
        key = job_dedupe_key(kind, chat_guid, payload, next_run, interval, daily_time)
        async with self.db.transaction():
            existing = await self.db.fetchval("SELECT id FROM jobs WHERE dedupe_key = ? AND enabled = 1", (key,))
            if existing is not None:
                raise DuplicateError(f"job {existing} already scheduled")
            job_id = await self.db.execute(
                "INSERT INTO jobs (kind, chat_guid, payload, next_run, interval, daily_time, enabled, dedupe_key, "
                "created_at) VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?)",
                (kind, chat_guid, json.dumps(payload, ensure_ascii=False), next_run, interval, daily_time, key, _now()),
            )
        job = await self.get(job_id)
        if job is None:
            raise DatabaseError("job was not stored")
        return job

    async def get(self, job_id: int) -> Job | None:
        """Read a job."""
        row = await self.db.fetchone("SELECT * FROM jobs WHERE id = ?", (job_id,))
        return Job.from_row(row) if row else None

    async def active(self, kind: str | None = None) -> list[Job]:
        """Enabled jobs, soonest first, optionally of one kind."""
        if kind is None:
            rows = await self.db.fetchall("SELECT * FROM jobs WHERE enabled = 1 ORDER BY next_run")
        else:
            rows = await self.db.fetchall(
                "SELECT * FROM jobs WHERE enabled = 1 AND kind = ? ORDER BY next_run", (kind,)
            )
        return [Job.from_row(row) for row in rows]

    async def count_active(self) -> int:
        """Number of enabled jobs."""
        return int(await self.db.fetchval("SELECT COUNT(*) FROM jobs WHERE enabled = 1", default=0))

    async def due(self, now: float, limit: int = 50) -> list[Job]:
        """Enabled jobs whose time has come."""
        rows = await self.db.fetchall(
            "SELECT * FROM jobs WHERE enabled = 1 AND next_run <= ? ORDER BY next_run LIMIT ?", (now, limit)
        )
        return [Job.from_row(row) for row in rows]

    async def next_time(self) -> float | None:
        """Time of the soonest enabled job."""
        value = await self.db.fetchval("SELECT MIN(next_run) FROM jobs WHERE enabled = 1")
        return float(value) if value is not None else None

    async def reschedule(self, job_id: int, next_run: float) -> None:
        """Move a job to its next run."""
        await self.db.execute("UPDATE jobs SET next_run = ? WHERE id = ?", (next_run, job_id))

    async def finish_run(self, job_id: int, *, error: str | None, disable: bool) -> None:
        """Record the outcome of one run."""
        await self.db.execute(
            "UPDATE jobs SET run_count = run_count + 1, last_run = ?, last_error = ?, "
            "fail_count = fail_count + ?, enabled = CASE WHEN ? THEN 0 ELSE enabled END WHERE id = ?",
            (_now(), error, int(error is not None), int(disable), job_id),
        )

    async def disable(self, job_id: int, kind: str | None = None) -> bool:
        """Cancel an enabled job, optionally only if it has ``kind``."""
        if kind is None:
            return await self.db.execute("UPDATE jobs SET enabled = 0 WHERE id = ? AND enabled = 1", (job_id,)) > 0
        return (
            await self.db.execute(
                "UPDATE jobs SET enabled = 0 WHERE id = ? AND enabled = 1 AND kind = ?", (job_id, kind)
            )
            > 0
        )

    async def set_enabled(self, job_id: int, enabled: bool) -> bool:
        """Pause or resume a job; resuming refuses a duplicate of an enabled job.

        Raises:
            DuplicateError: Resuming would duplicate an enabled job.
        """
        job = await self.get(job_id)
        if job is None:
            return False
        if enabled and not job.enabled:
            clash = await self.db.fetchval(
                "SELECT id FROM jobs WHERE dedupe_key = ? AND enabled = 1 AND id != ?", (job.dedupe_key, job_id)
            )
            if clash is not None:
                raise DuplicateError(f"job {clash} already scheduled")
        return await self.db.execute("UPDATE jobs SET enabled = ? WHERE id = ?", (int(enabled), job_id)) > 0

    async def of_kind(self, kind: str, include_disabled: bool = True) -> list[Job]:
        """Jobs of one kind, newest first."""
        sql = "SELECT * FROM jobs WHERE kind = ?" + ("" if include_disabled else " AND enabled = 1")
        rows = await self.db.fetchall(sql + " ORDER BY id DESC LIMIT 100", (kind,))
        return [Job.from_row(row) for row in rows]

    async def purge_finished(self, older_than: float) -> int:
        """Delete disabled jobs last touched before ``older_than``."""
        return await self.db.execute(
            "DELETE FROM jobs WHERE enabled = 0 AND COALESCE(last_run, created_at) < ?", (older_than,)
        )


class RuleRepo:
    """Automation rules."""

    def __init__(self, db: Database) -> None:
        self.db = db

    async def add(
        self,
        kind: str,
        scope: str,
        chat_guid: str | None,
        trigger: str,
        match_type: str,
        response: str = "",
        target_guid: str | None = None,
        cooldown: float = 60.0,
    ) -> Rule:
        """Create a rule.

        Raises:
            DuplicateError: The same rule already exists.
        """
        existing = await self.db.fetchval(
            "SELECT id FROM automation_rules WHERE kind = ? AND scope = ? AND COALESCE(chat_guid, '') = ? "
            "AND trigger = ? AND match_type = ?",
            (kind, scope, chat_guid or "", trigger, match_type),
        )
        if existing is not None:
            raise DuplicateError(f"rule {existing} already exists")
        rule_id = await self.db.execute(
            "INSERT INTO automation_rules (kind, scope, chat_guid, trigger, match_type, response, target_guid, "
            "cooldown, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (kind, scope, chat_guid, trigger, match_type, response, target_guid, cooldown, _now()),
        )
        rule = await self.get(rule_id)
        if rule is None:
            raise DatabaseError("rule was not stored")
        return rule

    async def get(self, rule_id: int) -> Rule | None:
        """Read a rule."""
        row = await self.db.fetchone("SELECT * FROM automation_rules WHERE id = ?", (rule_id,))
        return Rule.from_row(row) if row else None

    async def find(self, kind: str | None = None, chat_guid: str | None = None) -> list[Rule]:
        """Rules of a kind and/or chat."""
        sql = "SELECT * FROM automation_rules WHERE 1 = 1"
        params: list[Any] = []
        if kind is not None:
            sql += " AND kind = ?"
            params.append(kind)
        if chat_guid is not None:
            sql += " AND chat_guid = ?"
            params.append(chat_guid)
        rows = await self.db.fetchall(sql + " ORDER BY id", params)
        return [Rule.from_row(row) for row in rows]

    async def enabled(self) -> list[Rule]:
        """Every enabled rule."""
        rows = await self.db.fetchall("SELECT * FROM automation_rules WHERE enabled = 1 ORDER BY id")
        return [Rule.from_row(row) for row in rows]

    async def delete(self, rule_id: int, kind: str | None = None) -> bool:
        """Delete a rule, optionally only if it has ``kind``."""
        if kind is None:
            return await self.db.execute("DELETE FROM automation_rules WHERE id = ?", (rule_id,)) > 0
        return await self.db.execute("DELETE FROM automation_rules WHERE id = ? AND kind = ?", (rule_id, kind)) > 0

    async def delete_trigger(self, kind: str, chat_guid: str, trigger: str) -> bool:
        """Delete the rule of ``kind`` in a chat with the given trigger."""
        return (
            await self.db.execute(
                "DELETE FROM automation_rules WHERE kind = ? AND chat_guid = ? AND trigger = ?",
                (kind, chat_guid, trigger),
            )
            > 0
        )

    async def set_enabled(self, rule_id: int, enabled: bool) -> bool:
        """Switch one rule on or off."""
        return (
            await self.db.execute("UPDATE automation_rules SET enabled = ? WHERE id = ?", (int(enabled), rule_id)) > 0
        )

    async def hit(self, rule_id: int) -> None:
        """Count one use of a rule."""
        await self.db.execute(
            "UPDATE automation_rules SET hits = hits + 1, last_hit = ? WHERE id = ?", (_now(), rule_id)
        )


class GroupRepo:
    """Per-group moderation data."""

    def __init__(self, db: Database) -> None:
        self.db = db

    async def settings(self, chat_guid: str) -> GroupSettings:
        """Settings of a group (defaults when none are stored)."""
        value = await self.db.fetchval("SELECT settings FROM group_settings WHERE chat_guid = ?", (chat_guid,))
        return GroupSettings.from_json(value)

    async def save_settings(self, chat_guid: str, settings: GroupSettings) -> None:
        """Store the settings of a group."""
        await self.db.execute(
            "INSERT INTO group_settings (chat_guid, settings, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(chat_guid) DO UPDATE SET settings = excluded.settings, updated_at = excluded.updated_at",
            (chat_guid, settings.to_json(), _now()),
        )

    async def managed_groups(self) -> list[str]:
        """Groups that have stored settings."""
        rows = await self.db.fetchall("SELECT chat_guid FROM group_settings ORDER BY chat_guid")
        return [row["chat_guid"] for row in rows]

    async def add_word(self, chat_guid: str, word: str) -> bool:
        """Add a filtered word; returns ``False`` if it already existed."""
        exists = await self.db.fetchval("SELECT 1 FROM mod_words WHERE chat_guid = ? AND word = ?", (chat_guid, word))
        if exists is not None:
            return False
        await self.db.execute(
            "INSERT INTO mod_words (chat_guid, word, created_at) VALUES (?, ?, ?)", (chat_guid, word, _now())
        )
        return True

    async def delete_word(self, chat_guid: str, word: str) -> bool:
        """Remove a filtered word."""
        return await self.db.execute("DELETE FROM mod_words WHERE chat_guid = ? AND word = ?", (chat_guid, word)) > 0

    async def words(self, chat_guid: str) -> list[str]:
        """Filtered words of a group."""
        rows = await self.db.fetchall("SELECT word FROM mod_words WHERE chat_guid = ? ORDER BY word", (chat_guid,))
        return [row["word"] for row in rows]

    async def add_link_rule(self, chat_guid: str, pattern: str, action: str) -> bool:
        """Add or replace a link rule (``allow`` or ``block``)."""
        await self.db.execute(
            "INSERT INTO link_rules (chat_guid, pattern, action, created_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(chat_guid, pattern) DO UPDATE SET action = excluded.action",
            (chat_guid, pattern, action, _now()),
        )
        return True

    async def delete_link_rule(self, chat_guid: str, pattern: str) -> bool:
        """Remove a link rule."""
        return (
            await self.db.execute("DELETE FROM link_rules WHERE chat_guid = ? AND pattern = ?", (chat_guid, pattern))
            > 0
        )

    async def link_rules(self, chat_guid: str) -> list[tuple[str, str]]:
        """``(pattern, action)`` pairs of a group."""
        rows = await self.db.fetchall(
            "SELECT pattern, action FROM link_rules WHERE chat_guid = ? ORDER BY pattern", (chat_guid,)
        )
        return [(row["pattern"], row["action"]) for row in rows]

    async def list_add(self, chat_guid: str, user_guid: str, name: str, expires_at: float | None = None) -> None:
        """Put a user on a per-group list (``whitelist``, ``blacklist`` or ``muted``)."""
        await self.db.execute(
            "INSERT INTO user_lists (chat_guid, user_guid, list, expires_at, created_at) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(chat_guid, user_guid, list) DO UPDATE SET expires_at = excluded.expires_at",
            (chat_guid, user_guid, name, expires_at, _now()),
        )

    async def list_remove(self, chat_guid: str, user_guid: str, name: str) -> bool:
        """Take a user off a list."""
        return (
            await self.db.execute(
                "DELETE FROM user_lists WHERE chat_guid = ? AND user_guid = ? AND list = ?",
                (chat_guid, user_guid, name),
            )
            > 0
        )

    async def list_members(self, chat_guid: str, name: str, now: float | None = None) -> list[tuple[str, float | None]]:
        """Unexpired members of a list as ``(user_guid, expires_at)``."""
        moment = _now() if now is None else now
        rows = await self.db.fetchall(
            "SELECT user_guid, expires_at FROM user_lists WHERE chat_guid = ? AND list = ? "
            "AND (expires_at IS NULL OR expires_at > ?) ORDER BY created_at",
            (chat_guid, name, moment),
        )
        return [(row["user_guid"], row["expires_at"]) for row in rows]

    async def in_list(self, chat_guid: str, user_guid: str, name: str, now: float | None = None) -> bool:
        """Whether a user is currently on a list."""
        moment = _now() if now is None else now
        value = await self.db.fetchval(
            "SELECT 1 FROM user_lists WHERE chat_guid = ? AND user_guid = ? AND list = ? "
            "AND (expires_at IS NULL OR expires_at > ?)",
            (chat_guid, user_guid, name, moment),
        )
        return value is not None

    async def purge_expired(self, now: float | None = None) -> int:
        """Delete expired list entries."""
        moment = _now() if now is None else now
        return await self.db.execute(
            "DELETE FROM user_lists WHERE expires_at IS NOT NULL AND expires_at <= ?", (moment,)
        )

    async def add_warning(self, chat_guid: str, user_guid: str, reason: str, actor_guid: str | None) -> int:
        """Record a warning; returns the member's warning count afterwards."""
        await self.db.execute(
            "INSERT INTO warnings (chat_guid, user_guid, reason, actor_guid, created_at) VALUES (?, ?, ?, ?, ?)",
            (chat_guid, user_guid, reason, actor_guid, _now()),
        )
        return await self.warning_count(chat_guid, user_guid)

    async def warning_count(self, chat_guid: str, user_guid: str) -> int:
        """Number of warnings of a member."""
        return int(
            await self.db.fetchval(
                "SELECT COUNT(*) FROM warnings WHERE chat_guid = ? AND user_guid = ?", (chat_guid, user_guid), 0
            )
        )

    async def warnings(self, chat_guid: str, user_guid: str) -> list[MemberWarning]:
        """Warnings of a member, oldest first."""
        rows = await self.db.fetchall(
            "SELECT * FROM warnings WHERE chat_guid = ? AND user_guid = ? ORDER BY id", (chat_guid, user_guid)
        )
        return [MemberWarning(**row) for row in rows]

    async def remove_last_warning(self, chat_guid: str, user_guid: str) -> bool:
        """Delete the newest warning of a member."""
        return (
            await self.db.execute(
                "DELETE FROM warnings WHERE id = (SELECT MAX(id) FROM warnings WHERE chat_guid = ? AND user_guid = ?)",
                (chat_guid, user_guid),
            )
            > 0
        )

    async def clear_warnings(self, chat_guid: str, user_guid: str) -> int:
        """Delete every warning of a member."""
        return await self.db.execute(
            "DELETE FROM warnings WHERE chat_guid = ? AND user_guid = ?", (chat_guid, user_guid)
        )

    async def log(self, chat_guid: str, action: str, target_guid: str | None, reason: str, actor: str) -> None:
        """Append a moderation log entry."""
        await self.db.execute(
            "INSERT INTO mod_logs (chat_guid, action, target_guid, reason, actor, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (chat_guid, action, target_guid, reason, actor, _now()),
        )

    async def logs(self, chat_guid: str, limit: int = 20) -> list[ModLog]:
        """Newest moderation log entries of a group."""
        rows = await self.db.fetchall(
            "SELECT * FROM mod_logs WHERE chat_guid = ? ORDER BY id DESC LIMIT ?", (chat_guid, limit)
        )
        return [ModLog(**row) for row in rows]

    async def prune_logs(self, older_than: float) -> int:
        """Delete moderation logs older than ``older_than``."""
        return await self.db.execute("DELETE FROM mod_logs WHERE created_at < ?", (older_than,))

    async def add_report(
        self, chat_guid: str, reporter_guid: str, target_guid: str | None, message_id: str | None, reason: str
    ) -> int:
        """Record an internal report; returns its id."""
        return await self.db.execute(
            "INSERT INTO reports (chat_guid, reporter_guid, target_guid, message_id, reason, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (chat_guid, reporter_guid, target_guid, message_id, reason, _now()),
        )

    async def reports(self, chat_guid: str, status: str = "open", limit: int = 20) -> list[Report]:
        """Reports of a group with a status."""
        rows = await self.db.fetchall(
            "SELECT * FROM reports WHERE chat_guid = ? AND status = ? ORDER BY id DESC LIMIT ?",
            (chat_guid, status, limit),
        )
        return [Report(**row) for row in rows]

    async def close_report(self, chat_guid: str, report_id: int) -> bool:
        """Mark a report as handled."""
        return (
            await self.db.execute(
                "UPDATE reports SET status = 'closed' WHERE id = ? AND chat_guid = ? AND status = 'open'",
                (report_id, chat_guid),
            )
            > 0
        )


class Repositories:
    """All repositories bound to one database."""

    def __init__(self, db: Database) -> None:
        self.db = db
        self.prefs = PrefRepo(db)
        self.state = StateRepo(db)
        self.commands = CommandRepo(db)
        self.plugins = PluginRepo(db)
        self.sudo = SudoRepo(db)
        self.notes = NoteRepo(db)
        self.jobs = JobRepo(db)
        self.rules = RuleRepo(db)
        self.groups = GroupRepo(db)
