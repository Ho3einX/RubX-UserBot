"""A small in-memory TTL cache with size bound and hit statistics."""

from __future__ import annotations

import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from typing import Any, TypeVar, cast

__all__ = ["TTLCache"]

T = TypeVar("T")
_MISSING = object()


class TTLCache:
    """Least-recently-used cache whose entries expire after ``ttl`` seconds."""

    def __init__(self, ttl: float = 60.0, max_size: int = 1024) -> None:
        self.ttl = ttl
        self.max_size = max_size
        self._data: OrderedDict[str, tuple[float, Any]] = OrderedDict()
        self.hits = 0
        self.misses = 0

    def __len__(self) -> int:
        return len(self._data)

    def get(self, key: str, default: Any = None) -> Any:
        """Cached value of ``key`` or ``default`` when absent or expired."""
        item = self._data.get(key)
        if item is None or item[0] < time.monotonic():
            if item is not None:
                del self._data[key]
            self.misses += 1
            return default
        self._data.move_to_end(key)
        self.hits += 1
        return item[1]

    def set(self, key: str, value: Any, ttl: float | None = None) -> None:
        """Store ``value`` under ``key``."""
        self._data[key] = (time.monotonic() + (self.ttl if ttl is None else ttl), value)
        self._data.move_to_end(key)
        while len(self._data) > self.max_size:
            self._data.popitem(last=False)

    def invalidate(self, prefix: str = "") -> int:
        """Drop entries whose key starts with ``prefix`` (all when empty)."""
        keys = [key for key in self._data if key.startswith(prefix)]
        for key in keys:
            del self._data[key]
        return len(keys)

    async def get_or_set(self, key: str, factory: Callable[[], Awaitable[T]], ttl: float | None = None) -> T:
        """Return the cached value or compute, store and return it."""
        value = self.get(key, _MISSING)
        if value is not _MISSING:
            return cast(T, value)
        result = await factory()
        self.set(key, result, ttl)
        return result

    def stats(self) -> dict[str, Any]:
        """Size and hit ratio."""
        total = self.hits + self.misses
        return {
            "size": len(self._data),
            "max_size": self.max_size,
            "hits": self.hits,
            "misses": self.misses,
            "hit_ratio": round(self.hits / total, 3) if total else 0.0,
        }
