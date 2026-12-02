"""Database-backed job scheduler for scheduled messages, reminders and automation tasks.

Jobs survive restarts. Each job has a ``kind``; plugins register one handler
per kind. One-off jobs run once and are disabled; interval and daily jobs are
moved to their next time *before* they run, so a crash never makes a job run
twice. Missed runs are not replayed in bursts: a recurring job resumes at its
next future slot, and a one-off job missed by more than :data:`MISSED_GRACE`
is disabled instead of being sent late. Duplicates are refused by the
repository (same kind, chat, payload and schedule).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
import time
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from userbot.database.models import Job
from userbot.database.repo import JobRepo

if TYPE_CHECKING:
    from userbot.core.tasks import TaskManager

__all__ = ["MIN_INTERVAL", "MISSED_GRACE", "Scheduler", "SchedulerError", "next_daily"]

logger = logging.getLogger(__name__)

JobHandler = Callable[[Job], Awaitable[None]]

MIN_INTERVAL = 60.0
MISSED_GRACE = 6 * 3600.0
MAX_FAILURES = 5
IDLE_WAIT = 60.0
_DAILY = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


class SchedulerError(Exception):
    """A job request is invalid or over the limit."""


def next_daily(daily_time: str, tz_name: str, after: float) -> float:
    """Next timestamp after ``after`` at ``HH:MM`` local time in ``tz_name``."""
    match = _DAILY.match(daily_time)
    if not match:
        raise SchedulerError(f"invalid daily time {daily_time!r}, expected HH:MM")
    tz = ZoneInfo(tz_name)
    moment = datetime.fromtimestamp(after, tz)
    candidate = moment.replace(hour=int(match.group(1)), minute=int(match.group(2)), second=0, microsecond=0)
    if candidate.timestamp() <= after:
        candidate = (candidate + timedelta(days=1)).replace(
            hour=int(match.group(1)), minute=int(match.group(2)), second=0, microsecond=0
        )
    return candidate.timestamp()


class Scheduler:
    """Runs due jobs from the ``jobs`` table.

    Args:
        repo: Job repository.
        tasks: Task manager owning the scheduler loop and job runs.
        timezone: Callable returning the current time zone name (a preference).
        max_jobs: Callable returning the maximum number of active jobs.
    """

    def __init__(
        self,
        repo: JobRepo,
        tasks: TaskManager,
        timezone: Callable[[], str] = lambda: "UTC",
        max_jobs: Callable[[], int] = lambda: 100,
    ) -> None:
        self.repo = repo
        self.tasks = tasks
        self.timezone = timezone
        self.max_jobs = max_jobs
        self.handlers: dict[str, JobHandler] = {}
        self._wake = asyncio.Event()
        self._running: set[int] = set()
        self._loop_record: Any = None
        self.runs = 0
        self.failures = 0

    def register(self, kind: str, handler: JobHandler) -> None:
        """Handle jobs of ``kind`` with ``handler``."""
        self.handlers[kind] = handler

    def unregister(self, kind: str) -> None:
        """Stop handling ``kind`` (its jobs wait until a handler is registered again)."""
        self.handlers.pop(kind, None)

    @property
    def running(self) -> bool:
        """Whether the scheduler loop is active."""
        return self._loop_record is not None and not self._loop_record.task.done()

    def start(self) -> None:
        """Start the scheduler loop (idempotent)."""
        if not self.running:
            self._loop_record = self.tasks.spawn(self._loop(), "scheduler", owner="core")

    async def stop(self) -> None:
        """Stop the loop."""
        if self._loop_record is not None:
            self._loop_record.task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._loop_record.task
            self._loop_record = None

    def wake(self) -> None:
        """Re-evaluate the next due time now."""
        self._wake.set()

    async def add(
        self,
        kind: str,
        chat_guid: str,
        payload: dict[str, Any],
        run_at: float | None = None,
        interval: float | None = None,
        daily_time: str | None = None,
    ) -> Job:
        """Schedule a job.

        Exactly one of ``run_at`` (one-off), ``interval`` (seconds) or
        ``daily_time`` (``HH:MM``) must be given; ``run_at`` may accompany
        ``interval`` to set the first run.

        Raises:
            SchedulerError: Invalid schedule or too many jobs.
            DuplicateError: The same job already exists.
        """
        now = time.time()
        if daily_time is not None:
            first = next_daily(daily_time, self.timezone(), now)
        elif interval is not None:
            if interval < MIN_INTERVAL:
                raise SchedulerError(f"interval must be at least {int(MIN_INTERVAL)} seconds")
            first = run_at if run_at is not None else now + interval
        elif run_at is not None:
            if run_at <= now:
                raise SchedulerError("time must be in the future")
            first = run_at
        else:
            raise SchedulerError("a time, an interval or a daily time is required")
        if await self.repo.count_active() >= self.max_jobs():
            raise SchedulerError("too many scheduled jobs")
        job = await self.repo.add(kind, chat_guid, payload, first, interval, daily_time)
        self.wake()
        return job

    async def cancel(self, job_id: int, kind: str | None = None) -> bool:
        """Disable a job."""
        done = await self.repo.disable(job_id, kind)
        self.wake()
        return done

    def _next_after(self, job: Job, now: float) -> float | None:
        if job.daily_time:
            return next_daily(job.daily_time, self.timezone(), now)
        if job.interval:
            next_run = job.next_run + job.interval
            if next_run <= now:
                skipped = int((now - job.next_run) // job.interval) + 1
                next_run = job.next_run + skipped * job.interval
            return next_run
        return None

    async def run_due(self, now: float | None = None) -> int:
        """Start every due job; returns how many were started."""
        moment = time.time() if now is None else now
        started = 0
        for job in await self.repo.due(moment):
            if job.id in self._running:
                continue
            if job.kind not in self.handlers:
                continue
            next_run = self._next_after(job, moment)
            if next_run is not None:
                await self.repo.reschedule(job.id, next_run)
            elif moment - job.next_run > MISSED_GRACE:
                await self.repo.finish_run(job.id, error="missed", disable=True)
                logger.warning("Job %d was missed while offline and is cancelled", job.id)
                continue
            self._running.add(job.id)
            started += 1
            await self._execute(job)
        return started

    async def _execute(self, job: Job) -> None:
        handler = self.handlers[job.kind]
        error: str | None = None
        try:
            await handler(job)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"[:300]
            self.failures += 1
            logger.error("Job %d (%s) failed", job.id, job.kind, exc_info=True)
        finally:
            self._running.discard(job.id)
            self.runs += 1
        disable = not job.recurring or (error is not None and job.fail_count + 1 >= MAX_FAILURES)
        await self.repo.finish_run(job.id, error=error, disable=disable)

    async def _loop(self) -> None:
        while True:
            try:
                await self.run_due()
                next_time = await self.repo.next_time()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.error("Scheduler iteration failed", exc_info=True)
                next_time = None
            wait = IDLE_WAIT if next_time is None else max(0.5, min(IDLE_WAIT, next_time - time.time()))
            self._wake.clear()
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(self._wake.wait(), wait)
