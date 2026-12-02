"""Tracked background tasks with owners, cancellation and shutdown."""

from __future__ import annotations

import asyncio
import contextlib
import functools
import logging
import time
from collections.abc import Coroutine
from dataclasses import dataclass, field
from typing import Any

__all__ = ["TaskManager", "TaskRecord"]

logger = logging.getLogger(__name__)


@dataclass
class TaskRecord:
    """A running background task."""

    id: int
    name: str
    owner: str
    started: float
    task: asyncio.Task[Any] = field(repr=False)
    chat_guid: str | None = None

    @property
    def age(self) -> float:
        """Seconds since the task started."""
        return time.time() - self.started


class TaskManager:
    """Keeps references to background tasks so none is lost, and cancels them on shutdown.

    Args:
        limit: Maximum number of concurrent tracked tasks.
    """

    def __init__(self, limit: int = 200) -> None:
        self.limit = limit
        self._records: dict[int, TaskRecord] = {}
        self._next_id = 1
        self.completed = 0
        self.failed = 0
        self._closing = False

    def __len__(self) -> int:
        return len(self._records)

    def spawn(
        self,
        coro: Coroutine[Any, Any, Any],
        name: str,
        owner: str = "core",
        chat_guid: str | None = None,
    ) -> TaskRecord:
        """Start ``coro`` as a tracked task.

        Raises:
            RuntimeError: The manager is shutting down or the task limit is reached.
        """
        if self._closing:
            coro.close()
            raise RuntimeError("task manager is shutting down")
        if len(self._records) >= self.limit:
            coro.close()
            raise RuntimeError("too many background tasks")
        task_id = self._next_id
        self._next_id += 1
        task = asyncio.get_running_loop().create_task(coro, name=f"userbot:{owner}:{name}:{task_id}")
        record = TaskRecord(task_id, name, owner, time.time(), task, chat_guid)
        self._records[task_id] = record
        task.add_done_callback(functools.partial(self._finished, task_id))
        return record

    def _finished(self, task_id: int, task: asyncio.Task[Any]) -> None:
        record = self._records.pop(task_id, None)
        if task.cancelled():
            return
        error = task.exception()
        if error is None:
            self.completed += 1
            return
        self.failed += 1
        name = record.name if record else str(task_id)
        logger.error("Background task %s failed", name, exc_info=(type(error), error, error.__traceback__))

    def running(self, owner: str | None = None) -> list[TaskRecord]:
        """Running tasks, oldest first."""
        records = sorted(self._records.values(), key=lambda item: item.id)
        return [item for item in records if owner is None or item.owner == owner]

    def get(self, task_id: int) -> TaskRecord | None:
        """A running task by id."""
        return self._records.get(task_id)

    def cancel(self, task_id: int) -> bool:
        """Cancel one task."""
        record = self._records.get(task_id)
        if record is None:
            return False
        record.task.cancel()
        return True

    def cancel_owner(self, owner: str) -> int:
        """Cancel every task of an owner (a plugin being unloaded)."""
        records = self.running(owner)
        for record in records:
            record.task.cancel()
        return len(records)

    async def shutdown(self, timeout: float = 10.0) -> None:
        """Cancel every task and wait up to ``timeout`` seconds for them to end."""
        self._closing = True
        tasks = [record.task for record in self._records.values()]
        for task in tasks:
            task.cancel()
        if tasks:
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(asyncio.gather(*tasks, return_exceptions=True), timeout)
        self._records.clear()
