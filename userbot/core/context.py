"""The objects handed to command functions and message handlers."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any, cast

from userbot.config.permissions import Level
from userbot.core.args import ParsedArgs, UsageError
from userbot.core.formatting import MAX_MESSAGE, Formatter, truncate
from userbot.core.logger import secrets

if TYPE_CHECKING:
    from rubx import Client
    from rubx.types import Update

    from userbot.core.app import Application
    from userbot.core.client import UserbotClient
    from userbot.core.command import CommandSpec

__all__ = ["Context", "MessageEvent", "StopPropagation", "UserError", "chat_type_of", "first_message"]

logger = logging.getLogger(__name__)


class UserError(Exception):
    """A failure to report to the user with a translated message.

    Args:
        key: Translation key.
        values: Placeholder values.
    """

    def __init__(self, key: str, **values: Any) -> None:
        super().__init__(key)
        self.key = key
        self.values = values


class StopPropagation(Exception):
    """Raised by a message handler to keep later handlers from seeing the message."""


def chat_type_of(guid: str | None) -> str:
    """``group``, ``channel`` or ``private`` from a guid prefix."""
    if not guid:
        return "private"
    if guid.startswith("g0"):
        return "group"
    if guid.startswith("c0"):
        return "channel"
    return "private"


def first_message(result: Any) -> Any:
    """The first item of ``result.messages`` or ``None``."""
    if result is None:
        return None
    messages = result.messages
    if isinstance(messages, list) and messages:
        return messages[0]
    return None


class _Base:
    """Shared helpers of commands and events."""

    app: Application
    message: Update

    @property
    def client(self) -> UserbotClient:
        """The userbot client wrapper."""
        return self.app.client

    @property
    def api(self) -> Client:
        """The underlying RubX client."""
        return self.app.client.raw

    @property
    def chat_guid(self) -> str:
        """Guid of the chat the message belongs to."""
        return str(self.message.object_guid or "")

    @property
    def author_guid(self) -> str:
        """Guid of the message author (the chat for private chats without author)."""
        return str(self.message.author_guid or self.message.object_guid or "")

    @property
    def message_id(self) -> str:
        """Id of the message."""
        return str(self.message.message_id or "")

    @property
    def chat_type(self) -> str:
        """``private``, ``group`` or ``channel``."""
        return chat_type_of(self.chat_guid)

    @property
    def text(self) -> str:
        """Message text or caption, empty when none."""
        value = self.message.text
        return value if isinstance(value, str) else ""

    @property
    def lang(self) -> str:
        """Current interface language."""
        return str(self.app.prefs.get("language"))

    def t(self, key: str, **values: Any) -> str:
        """Translated string in the current language."""
        return self.app.i18n.get(self.lang, key, **values)

    def when(self, stamp: Any, pattern: str = "%Y-%m-%d %H:%M") -> str:
        """A timestamp formatted in the configured time zone."""
        from userbot.core.timeparse import format_time

        try:
            value = float(stamp)
        except (TypeError, ValueError):
            return "-"
        return format_time(value, str(self.app.prefs.get("timezone")), pattern)

    @property
    def fmt(self) -> Formatter:
        """Formatter in the current theme."""
        return Formatter(str(self.app.prefs.get("theme")))


class Context(_Base):
    """Everything a command needs: the message, its arguments and the application.

    Attributes:
        spec: The command being run.
        args: Parsed arguments.
        prefix: The prefix the user typed.
        invoked: The name or alias the user typed.
        level: Permission level of the author.
    """

    def __init__(
        self,
        app: Application,
        message: Update,
        spec: CommandSpec,
        args: ParsedArgs,
        prefix: str,
        invoked: str,
        level: Level,
    ) -> None:
        self.app = app
        self.message = message
        self.spec = spec
        self.args = args
        self.prefix = prefix
        self.invoked = invoked
        self.level = level
        self.response_id: str | None = None
        self._reply_cache: Any = None
        self._reply_loaded = False

    @property
    def is_owner(self) -> bool:
        """Whether the author is the account owner."""
        return self.level >= Level.OWNER

    @property
    def reply_message_id(self) -> str | None:
        """Id of the message this command replies to."""
        value = self.message.reply_message_id
        return str(value) if value else None

    def usage(self) -> str:
        """Usage line of the current command."""
        return f"{self.prefix}{self.spec.name} {self.spec.usage}".strip()

    def can_edit_trigger(self) -> bool:
        """Whether answers may replace the triggering message (owner's own message)."""
        return bool(self.message.is_me) and bool(self.app.prefs.get("edit_responses"))

    async def respond(self, text: str, parse_mode: str | None = None) -> Update | None:
        """Answer the command.

        The first answer edits the owner's command message when allowed,
        otherwise it is sent as a reply. Later answers edit that same message,
        so progress updates do not flood the chat.
        """
        body = truncate(secrets.redact(text), MAX_MESSAGE)
        if self.response_id is None and self.can_edit_trigger():
            self.response_id = self.message_id
        if self.response_id is not None:
            try:
                return await self.client.edit_text(self.chat_guid, self.response_id, body, parse_mode=parse_mode)
            except Exception as error:
                logger.debug("Edit failed (%s); sending a reply instead", type(error).__name__)
        result = await self.client.send_text(self.chat_guid, body, reply_to=self.message_id, parse_mode=parse_mode)
        self.response_id = str(result.message_id) if result is not None and result.message_id else None
        return result

    async def reply(self, text: str, parse_mode: str | None = None) -> Update:
        """Send a new message replying to the command message."""
        body = truncate(secrets.redact(text), MAX_MESSAGE)
        return await self.client.send_text(self.chat_guid, body, reply_to=self.message_id, parse_mode=parse_mode)

    async def get_reply(self) -> Update | None:
        """The replied-to message, fetched once."""
        if not self._reply_loaded:
            self._reply_loaded = True
            reply_id = self.reply_message_id
            if reply_id:
                result = await self.client.call(
                    self.api.get_messages_by_id, self.chat_guid, [reply_id], idempotent=True
                )
                self._reply_cache = first_message(result)
        return cast("Update | None", self._reply_cache)

    async def require_reply(self) -> Update:
        """The replied-to message, or a :class:`UserError` when there is none."""
        replied = await self.get_reply()
        if replied is None:
            raise UserError("error.reply_required")
        return replied

    @staticmethod
    def looks_like_user(value: str | None) -> bool:
        """Whether an argument is a user reference (``u0...`` guid or ``@username``)."""
        return bool(value) and (str(value).startswith("@") or (str(value).startswith("u0") and len(str(value)) > 10))

    async def resolve_user(self, value: str | None = None, use_reply: bool = True) -> str | None:
        """Turn ``u0...``, ``@username`` or the replied message into a user guid.

        Plain words are not treated as usernames, so ``.warn spamming`` while
        replying warns the replied author with the reason "spamming".
        """
        if value and not self.looks_like_user(value) and use_reply and self.reply_message_id:
            value = None
        if value:
            candidate = value.strip()
            if candidate.startswith("u0") and len(candidate) > 10:
                return candidate
            if candidate.startswith("@"):
                username = candidate.lstrip("@")
                result = await self.client.call(self.api.get_object_by_username, username, idempotent=True)
                guid = result.find_keys(("user_guid", "object_guid")) if result is not None else None
                if isinstance(guid, str) and guid:
                    return guid
                raise UserError("error.user_not_found", user=candidate)
            raise UserError("error.user_not_found", user=candidate)
        if use_reply and self.reply_message_id:
            replied = await self.get_reply()
            if replied is not None and replied.author_guid:
                return str(replied.author_guid)
        return None

    async def require_user(self, index: int = 0) -> str:
        """User from argument ``index`` or the reply, else a usage error."""
        guid = await self.resolve_user(self.args.get(index))
        if guid is None:
            raise UsageError("user required")
        return guid

    async def confirm(self, description: str, action: Callable[[], Awaitable[str | None]]) -> None:
        """Ask the user to confirm ``action`` with ``.confirm`` before it runs.

        The owner may skip the question deliberately with the ``--yes`` flag.
        """
        if self.args.flag("yes") and self.is_owner:
            result = await action()
            if result is not None:
                await self.respond(result or self.t("confirm.done"))
            return
        pending = self.app.confirmations.request(self.chat_guid, self.author_guid, description, action)
        prefix = self.app.prefixes[0]
        seconds = int(self.app.confirmations.timeout)
        await self.respond(
            self.t("confirm.ask", action=description, prefix=prefix, token=pending.token, seconds=seconds)
        )


class MessageEvent(_Base):
    """A message delivered to plugin message handlers."""

    def __init__(self, app: Application, message: Update, plugin: str, handled_as_command: bool = False) -> None:
        self.app = app
        self.message = message
        self.plugin = plugin
        self.handled_as_command = handled_as_command

    @property
    def is_own(self) -> bool:
        """Whether the account itself wrote the message."""
        return bool(self.message.is_me)
