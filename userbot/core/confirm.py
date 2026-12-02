"""Confirmation of destructive actions.

A destructive command registers a pending action and tells the user to send
``.confirm``. Only the same user in the same chat can confirm, only once, and
only before the confirmation expires.
"""

from __future__ import annotations

import secrets
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

__all__ = ["ConfirmationManager", "PendingAction"]

Action = Callable[[], Awaitable[str | None]]


@dataclass
class PendingAction:
    """An action waiting for confirmation."""

    token: str
    chat_guid: str
    user_guid: str
    description: str
    action: Action
    expires_at: float


class ConfirmationManager:
    """Holds at most one pending action per (chat, user)."""

    def __init__(self, timeout: float = 60.0) -> None:
        self.timeout = timeout
        self._pending: dict[tuple[str, str], PendingAction] = {}

    def request(self, chat_guid: str, user_guid: str, description: str, action: Action) -> PendingAction:
        """Register ``action``; a previous pending action of the same user and chat is replaced."""
        self._purge()
        pending = PendingAction(
            token=secrets.token_hex(3),
            chat_guid=chat_guid,
            user_guid=user_guid,
            description=description,
            action=action,
            expires_at=time.monotonic() + self.timeout,
        )
        self._pending[(chat_guid, user_guid)] = pending
        return pending

    def pop(self, chat_guid: str, user_guid: str, token: str | None = None) -> PendingAction | None:
        """Take the pending action of a user in a chat, if still valid (and matching ``token`` when given)."""
        self._purge()
        pending = self._pending.get((chat_guid, user_guid))
        if pending is None or (token is not None and token != pending.token):
            return None
        del self._pending[(chat_guid, user_guid)]
        return pending

    def cancel(self, chat_guid: str, user_guid: str) -> bool:
        """Drop the pending action of a user in a chat."""
        return self._pending.pop((chat_guid, user_guid), None) is not None

    def _purge(self) -> None:
        now = time.monotonic()
        for key in [key for key, item in self._pending.items() if item.expires_at < now]:
            del self._pending[key]

    def __len__(self) -> int:
        self._purge()
        return len(self._pending)
