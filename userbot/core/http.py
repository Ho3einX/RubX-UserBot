"""Optional external HTTP services (weather, translation, IP info).

These calls never touch Rubika; RubX keeps its own HTTP session for that. One
shared :mod:`aiohttp` session (aiohttp is a RubX dependency) is created on
first use, bounded by a timeout and a response size limit, and can be
switched off globally with the ``external_services`` preference.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

__all__ = ["ExternalHTTP", "ServiceDisabled", "ServiceError"]

logger = logging.getLogger(__name__)

MAX_BYTES = 1_000_000
USER_AGENT = "RubX-Userbot/1.0 (+https://github.com/Ho3einX/RubX-UserBot)"


class ServiceDisabled(Exception):
    """External services are switched off."""


class ServiceError(Exception):
    """The external service failed or answered with something unusable."""


class ExternalHTTP:
    """Lazy aiohttp session for optional third-party services."""

    def __init__(self, timeout: float = 15.0, enabled: bool = True) -> None:
        self.timeout = timeout
        self.enabled = enabled
        self._session: Any = None
        self._lock = asyncio.Lock()
        self.requests = 0
        self.failures = 0

    async def _get_session(self) -> Any:
        async with self._lock:
            if self._session is None or self._session.closed:
                import aiohttp

                self._session = aiohttp.ClientSession(
                    timeout=aiohttp.ClientTimeout(total=self.timeout), headers={"User-Agent": USER_AGENT}
                )
            return self._session

    async def get_bytes(self, url: str, params: dict[str, Any] | None = None) -> bytes:
        """GET ``url`` and return at most :data:`MAX_BYTES` of body.

        Raises:
            ServiceDisabled: External services are off.
            ServiceError: Network error, non-2xx status or oversized body.
        """
        if not self.enabled:
            raise ServiceDisabled("external services are disabled")
        session = await self._get_session()
        self.requests += 1
        try:
            async with session.get(url, params=params) as response:
                if response.status >= 400:
                    raise ServiceError(f"HTTP {response.status}")
                data = bytearray()
                async for chunk in response.content.iter_chunked(65536):
                    data.extend(chunk)
                    if len(data) > MAX_BYTES:
                        break
        except ServiceError:
            self.failures += 1
            raise
        except Exception as error:
            self.failures += 1
            raise ServiceError(type(error).__name__) from error
        if len(data) > MAX_BYTES:
            self.failures += 1
            raise ServiceError("response too large")
        return bytes(data)

    async def get_json(self, url: str, params: dict[str, Any] | None = None) -> Any:
        """GET ``url`` and decode JSON."""
        data = await self.get_bytes(url, params)
        try:
            return json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            self.failures += 1
            raise ServiceError("invalid JSON") from error

    async def get_text(self, url: str, params: dict[str, Any] | None = None) -> str:
        """GET ``url`` and decode UTF-8 text."""
        return (await self.get_bytes(url, params)).decode("utf-8", errors="replace")

    async def close(self) -> None:
        """Close the session (idempotent)."""
        if self._session is not None and not self._session.closed:
            await self._session.close()
        self._session = None
