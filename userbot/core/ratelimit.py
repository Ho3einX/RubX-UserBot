"""Sliding-window rate limiting and per-key cooldowns."""

from __future__ import annotations

import time
from collections import defaultdict, deque
from collections.abc import Callable

__all__ = ["Cooldowns", "SlidingWindow"]


class SlidingWindow:
    """Allow at most ``limit`` events per ``window`` seconds for each key."""

    def __init__(self, limit: int, window: float, clock: Callable[[], float] | None = None) -> None:
        self.limit = limit
        self.window = window
        self._events: defaultdict[str, deque[float]] = defaultdict(deque)
        self._clock: Callable[[], float] = clock or time.monotonic

    def _trim(self, key: str, now: float) -> deque[float]:
        events = self._events[key]
        while events and now - events[0] >= self.window:
            events.popleft()
        return events

    def allow(self, key: str = "") -> bool:
        """Record an event for ``key`` if the limit permits; returns whether it was allowed."""
        now = self._clock()
        events = self._trim(key, now)
        if len(events) >= self.limit:
            return False
        events.append(now)
        return True

    def count(self, key: str = "") -> int:
        """Events of ``key`` inside the current window."""
        return len(self._trim(key, self._clock()))

    def retry_after(self, key: str = "") -> float:
        """Seconds until ``key`` may act again (0 when allowed now)."""
        now = self._clock()
        events = self._trim(key, now)
        if len(events) < self.limit:
            return 0.0
        return max(0.0, self.window - (now - events[0]))

    def reset(self, key: str | None = None) -> None:
        """Forget events of one key or of every key."""
        if key is None:
            self._events.clear()
        else:
            self._events.pop(key, None)


class Cooldowns:
    """Remembers when each key last acted."""

    def __init__(self) -> None:
        self._last: dict[str, float] = {}

    def remaining(self, key: str, cooldown: float) -> float:
        """Seconds left before ``key`` may act again."""
        last = self._last.get(key)
        if last is None or cooldown <= 0:
            return 0.0
        return max(0.0, cooldown - (time.monotonic() - last))

    def touch(self, key: str) -> None:
        """Mark ``key`` as having acted now."""
        self._last[key] = time.monotonic()
        if len(self._last) > 10_000:
            cutoff = time.monotonic() - 3600
            self._last = {item: value for item, value in self._last.items() if value > cutoff}
