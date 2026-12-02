"""Scheduler: one-off, interval and daily jobs, duplicates, failures and missed runs."""

from __future__ import annotations

import time

import pytest

from userbot.core.app import Application
from userbot.core.scheduler import MISSED_GRACE, SchedulerError, next_daily
from userbot.database.models import Job
from userbot.database.repo import DuplicateError


async def test_one_off_runs_once(bare_app: Application) -> None:
    ran: list[int] = []

    async def handler(job: Job) -> None:
        ran.append(job.id)

    scheduler = bare_app.scheduler
    scheduler.register("test", handler)
    job = await scheduler.add("test", "u0x", {"a": 1}, run_at=time.time() + 10)
    assert await scheduler.run_due(time.time()) == 0
    assert await scheduler.run_due(time.time() + 11) == 1
    assert await scheduler.run_due(time.time() + 12) == 0
    stored = await bare_app.repos.jobs.get(job.id)
    assert ran == [job.id] and stored is not None and not stored.enabled and stored.run_count == 1


async def test_interval_reschedules_before_running_and_skips_missed(bare_app: Application) -> None:
    ran: list[float] = []

    async def handler(job: Job) -> None:
        ran.append(job.next_run)

    scheduler = bare_app.scheduler
    scheduler.register("tick", handler)
    start = time.time() + 60
    job = await scheduler.add("tick", "u0x", {}, run_at=start, interval=60)
    await scheduler.run_due(start + 600)
    stored = await bare_app.repos.jobs.get(job.id)
    assert stored is not None and stored.enabled
    assert stored.next_run > start + 600 and (stored.next_run - start) % 60 == 0
    assert len(ran) == 1


async def test_validation_limits_and_duplicates(bare_app: Application) -> None:
    scheduler = bare_app.scheduler
    with pytest.raises(SchedulerError):
        await scheduler.add("x", "u0x", {}, interval=5)
    with pytest.raises(SchedulerError):
        await scheduler.add("x", "u0x", {}, run_at=time.time() - 1)
    with pytest.raises(SchedulerError):
        await scheduler.add("x", "u0x", {})
    with pytest.raises(SchedulerError):
        await scheduler.add("x", "u0x", {}, daily_time="25:00")
    when = time.time() + 100
    await scheduler.add("x", "u0x", {"t": 1}, run_at=when)
    with pytest.raises(DuplicateError):
        await scheduler.add("x", "u0x", {"t": 1}, run_at=when)
    await bare_app.prefs.set("max_jobs", 1)
    with pytest.raises(SchedulerError, match="too many"):
        await scheduler.add("x", "u0x", {"t": 2}, run_at=when)


async def test_failures_disable_recurring_after_limit(bare_app: Application) -> None:
    async def handler(job: Job) -> None:
        raise RuntimeError("fail")

    scheduler = bare_app.scheduler
    scheduler.register("bad", handler)
    job = await scheduler.add("bad", "u0x", {}, run_at=time.time() + 1, interval=60)
    now = time.time()
    for step in range(6):
        await bare_app.repos.jobs.reschedule(job.id, now)
        await scheduler.run_due(now + step)
    stored = await bare_app.repos.jobs.get(job.id)
    assert stored is not None and not stored.enabled and stored.fail_count == 5
    assert stored.last_error and "fail" in stored.last_error


async def test_missed_one_off_is_cancelled(bare_app: Application) -> None:
    async def handler(job: Job) -> None:
        raise AssertionError("must not run")

    scheduler = bare_app.scheduler
    scheduler.register("late", handler)
    job = await scheduler.add("late", "u0x", {}, run_at=time.time() + 1)
    await scheduler.run_due(time.time() + MISSED_GRACE + 10)
    stored = await bare_app.repos.jobs.get(job.id)
    assert stored is not None and not stored.enabled and stored.last_error == "missed"


async def test_jobs_without_handler_wait(bare_app: Application) -> None:
    job = await bare_app.scheduler.add("orphan", "u0x", {}, run_at=time.time() + 1)
    assert await bare_app.scheduler.run_due(time.time() + 5) == 0
    assert await bare_app.scheduler.cancel(job.id)
    assert not await bare_app.scheduler.cancel(job.id)


def test_next_daily() -> None:
    base = 1_700_000_000.0
    first = next_daily("08:30", "Asia/Tehran", base)
    assert first > base and first - base <= 86400
    assert next_daily("08:30", "Asia/Tehran", first) - first == pytest.approx(86400)
    with pytest.raises(SchedulerError):
        next_daily("8.30", "UTC", base)


async def test_loop_runs_jobs(bare_app: Application) -> None:
    import asyncio

    done = asyncio.Event()

    async def handler(job: Job) -> None:
        done.set()

    bare_app.scheduler.register("loop", handler)
    assert bare_app.scheduler.running
    await bare_app.scheduler.add("loop", "u0x", {}, run_at=time.time() + 0.6)
    await asyncio.wait_for(done.wait(), 5)
