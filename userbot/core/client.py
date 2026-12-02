"""Thin wrapper around one :class:`rubx.Client`.

The wrapper adds what a userbot needs on top of RubX without touching its
protocol code: controlled retries for transient errors, an outgoing rate
limit, recognition of the bot's own messages so they are never executed as
commands, and secret registration for log redaction. Every Rubika call goes
through the wrapped RubX client and its shared HTTP session.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any, TypeVar

from rubx import exceptions

from userbot.core.logger import secrets
from userbot.core.ratelimit import SlidingWindow

if TYPE_CHECKING:
    from rubx import Client
    from rubx.types import Update

    from userbot.config.settings import Settings

__all__ = ["Prompt", "UserbotClient", "build_rubx_client"]

logger = logging.getLogger(__name__)

T = TypeVar("T")
Prompt = Callable[[str], Awaitable[str] | str]

ECHO_TTL = 30.0
ECHO_CAPACITY = 500


def build_rubx_client(settings: Settings) -> Client:
    """Create the RubX client described by ``settings``.

    A string session from the environment wins over the session file.
    """
    from rubx import Client, StringSession

    session: Any = StringSession(settings.session_string) if settings.session_string else str(settings.session_path)
    return Client(
        session,
        phone_number=settings.phone_number,
        parse_mode="markdown",
        lang_code=settings.language,
        platform="Android" if settings.platform == "Android" else "PWA",
        proxy=settings.proxy,
    )


class UserbotClient:
    """The userbot's handle on the Rubika account.

    Args:
        raw: The RubX client.
        send_limit: Messages allowed per window for everything the bot sends.
    """

    def __init__(self, raw: Client, send_limit: SlidingWindow | None = None) -> None:
        self.raw = raw
        self.send_limit = send_limit or SlidingWindow(limit=20, window=10.0)
        self._echo_texts: OrderedDict[tuple[str, str], float] = OrderedDict()
        self._echo_ids: OrderedDict[str, float] = OrderedDict()
        self.api_calls = 0
        self.api_errors = 0
        self.retries = 0
        self.connected_at: float | None = None
        self._throttle_lock = asyncio.Lock()

    @property
    def guid(self) -> str | None:
        """Guid of the logged-in account."""
        guid = self.raw.guid
        return str(guid) if guid else None

    async def start(self, code_callback: Prompt | None = None, password_callback: Prompt | None = None) -> None:
        """Log in if needed and load the account. Secrets are registered for redaction."""
        await self.raw.start(code_callback=code_callback, password_callback=password_callback)
        secrets.add(self.raw.auth)
        secrets.add(self.raw.private_key)
        self.connected_at = time.time()

    async def stop(self) -> None:
        """Stop listening and close RubX connections (idempotent)."""
        await self.raw.stop()

    async def call(
        self,
        func: Callable[..., Awaitable[T]],
        *args: Any,
        idempotent: bool = False,
        attempts: int = 3,
        **kwargs: Any,
    ) -> T:
        """Call a RubX coroutine method with controlled retries.

        ``TooRequests`` is always retried with exponential backoff (the server
        refused the request, so repeating it cannot duplicate anything).
        Network failures are retried only for ``idempotent`` calls.
        """
        delay = 1.5
        for attempt in range(1, attempts + 1):
            self.api_calls += 1
            try:
                return await func(*args, **kwargs)
            except exceptions.TooRequests:
                self.api_errors += 1
                if attempt == attempts:
                    raise
                logger.warning("Rate limited by Rubika; retrying in %.1fs", delay)
            except (exceptions.NetworkError, exceptions.NoConnection):
                self.api_errors += 1
                if not idempotent or attempt == attempts:
                    raise
                logger.warning("Network error; retrying in %.1fs", delay)
            except exceptions.RubXError:
                self.api_errors += 1
                raise
            self.retries += 1
            await asyncio.sleep(delay)
            delay = min(delay * 2, 20.0)
        raise RuntimeError("unreachable")

    async def throttle(self) -> None:
        """Wait until the outgoing rate limit allows one more message."""
        async with self._throttle_lock:
            wait = self.send_limit.retry_after("send")
            if wait > 0:
                await asyncio.sleep(wait)
            self.send_limit.allow("send")

    def _plain(self, text: str) -> str:
        """The text Rubika will show after RubX converts Markdown to metadata."""
        try:
            converted = self.raw.markdown.to_metadata(text)
            plain = str(converted.get("text", text))
        except Exception:
            plain = text
        return plain.strip()[:200]

    def mark_outgoing(self, chat_guid: str, text: str) -> None:
        """Remember that the bot is sending ``text`` to ``chat_guid``."""
        now = time.monotonic()
        self._echo_texts[(chat_guid, self._plain(text))] = now
        self._trim(now)

    def mark_sent(self, chat_guid: str, result: Any) -> None:
        """Remember the message id of a message the bot sent."""
        message_id = getattr(result, "message_id", None) if result is not None else None
        if message_id:
            self._echo_ids[f"{chat_guid}:{message_id}"] = time.monotonic()

    def _trim(self, now: float) -> None:
        for store in (self._echo_texts, self._echo_ids):
            while store and (len(store) > ECHO_CAPACITY or now - next(iter(store.values())) > ECHO_TTL):
                store.popitem(last=False)

    def is_own_echo(self, chat_guid: str, message_id: Any, text: str | None) -> bool:
        """Whether an incoming own message is one the bot itself just sent."""
        now = time.monotonic()
        self._trim(now)
        if message_id is not None and f"{chat_guid}:{message_id}" in self._echo_ids:
            return True
        if text is None:
            return False
        key = (chat_guid, text.strip()[:200])
        if key in self._echo_texts:
            del self._echo_texts[key]
            return True
        return False

    async def send_text(
        self,
        chat_guid: str,
        text: str,
        reply_to: str | None = None,
        parse_mode: str | None = None,
    ) -> Update:
        """Send a text message through RubX, throttled and marked as the bot's own."""
        await self.throttle()
        self.mark_outgoing(chat_guid, text)
        result = await self.call(
            self.raw.send_message, chat_guid, text, reply_to_message_id=reply_to, parse_mode=parse_mode
        )
        self.mark_sent(chat_guid, result)
        return result

    async def edit_text(self, chat_guid: str, message_id: str, text: str, parse_mode: str | None = None) -> Update:
        """Edit a message through RubX."""
        await self.throttle()
        self.mark_outgoing(chat_guid, text)
        result = await self.call(self.raw.edit_message, chat_guid, message_id, text, parse_mode=parse_mode)
        return result
