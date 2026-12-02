"""The ``@command`` and ``@on_message`` decorators and the command registry.

Decorators only attach a spec to the function; the plugin manager collects
specs when it loads a plugin and removes them when it unloads it, so a
plugin's commands never outlive the plugin.

Example::

    from userbot.core.command import command

    @command("ping", aliases=["p"], description="Check latency", description_fa="بررسی تاخیر")
    async def ping(ctx):
        await ctx.respond("Pong!")
"""

from __future__ import annotations

import difflib
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, TypeVar

from userbot.config.permissions import Level

if TYPE_CHECKING:
    from userbot.core.context import Context, MessageEvent

__all__ = [
    "CHAT_TYPES",
    "COMMAND_ATTR",
    "EVENT_ATTR",
    "CommandRegistry",
    "CommandSpec",
    "EventSpec",
    "RegistryError",
    "command",
    "on_message",
]

COMMAND_ATTR = "__userbot_command__"
EVENT_ATTR = "__userbot_event__"
CHAT_TYPES = frozenset({"private", "group", "channel"})

CommandFunc = Callable[["Context"], Awaitable[Any]]
EventFunc = Callable[["MessageEvent"], Awaitable[Any]]
F = TypeVar("F", bound=Callable[..., Any])


class RegistryError(Exception):
    """A command name or alias is already taken."""


@dataclass
class CommandSpec:
    """Everything the dispatcher needs to know about one command."""

    name: str
    func: CommandFunc
    aliases: tuple[str, ...] = ()
    description: str = ""
    description_fa: str = ""
    usage: str = ""
    category: str = ""
    permission: Level = Level.OWNER
    cooldown: float = 0.0
    chat_types: frozenset[str] | None = None
    requires_reply: bool = False
    min_args: int = 0
    hidden: bool = False
    plugin: str = ""

    def describe(self, lang: str) -> str:
        """Description in ``lang``, falling back to English."""
        if lang == "fa" and self.description_fa:
            return self.description_fa
        return self.description

    @property
    def names(self) -> tuple[str, ...]:
        """The name followed by every alias."""
        return (self.name, *self.aliases)


@dataclass
class EventSpec:
    """A message handler a plugin subscribes to every incoming message."""

    func: EventFunc
    name: str
    priority: int = 50
    include_own: bool = False
    include_commands: bool = False
    chat_types: frozenset[str] | None = None
    plugin: str = ""


def _normalize_name(name: str) -> str:
    value = name.strip().lower()
    if not value or not all(char.isalnum() or char == "_" for char in value) or value.isdigit():
        raise ValueError(f"invalid command name: {name!r}")
    return value


def command(
    name: str,
    *,
    aliases: Iterable[str] = (),
    description: str = "",
    description_fa: str = "",
    usage: str = "",
    category: str = "",
    permission: Level = Level.OWNER,
    cooldown: float = 0.0,
    chat_types: Iterable[str] | None = None,
    requires_reply: bool = False,
    min_args: int = 0,
    hidden: bool = False,
) -> Callable[[F], F]:
    """Mark an async function ``func(ctx)`` as a command.

    Args:
        name: Command name without prefix.
        aliases: Other names.
        description: English one-line description.
        description_fa: Persian one-line description.
        usage: Argument synopsis, e.g. ``"<user> [reason]"``.
        category: Help category; defaults to the plugin name.
        permission: Minimum :class:`Level` needed (owner by default).
        cooldown: Seconds between two uses by the same user in the same chat.
        chat_types: Allowed chat types (``private``, ``group``, ``channel``); all by default.
        requires_reply: The command must be sent as a reply.
        min_args: Minimum number of positional arguments.
        hidden: Leave out of ``.help`` listings.
    """
    types = frozenset(chat_types) if chat_types is not None else None
    if types is not None and not types <= CHAT_TYPES:
        raise ValueError(f"unknown chat types: {sorted(types - CHAT_TYPES)}")
    primary = _normalize_name(name)
    alias_names = tuple(_normalize_name(alias) for alias in aliases)

    def decorator(func: F) -> F:
        spec = CommandSpec(
            name=primary,
            func=func,
            aliases=alias_names,
            description=description,
            description_fa=description_fa,
            usage=usage,
            category=category,
            permission=permission,
            cooldown=cooldown,
            chat_types=types,
            requires_reply=requires_reply,
            min_args=min_args,
            hidden=hidden,
        )
        setattr(func, COMMAND_ATTR, spec)
        return func

    return decorator


def on_message(
    *,
    name: str | None = None,
    priority: int = 50,
    include_own: bool = False,
    include_commands: bool = False,
    chat_types: Iterable[str] | None = None,
) -> Callable[[F], F]:
    """Subscribe an async function ``func(event)`` to incoming messages.

    Args:
        name: Identifier shown in diagnostics; the function name by default.
        priority: Lower runs first.
        include_own: Also receive messages sent by the account itself.
        include_commands: Also receive messages that were handled as commands.
        chat_types: Only these chat types.
    """
    types = frozenset(chat_types) if chat_types is not None else None

    def decorator(func: F) -> F:
        spec = EventSpec(
            func=func,
            name=name or func.__name__,
            priority=priority,
            include_own=include_own,
            include_commands=include_commands,
            chat_types=types,
        )
        setattr(func, EVENT_ATTR, spec)
        return func

    return decorator


@dataclass
class CommandRegistry:
    """Name and alias lookup for every loaded command."""

    commands: dict[str, CommandSpec] = field(default_factory=dict)
    _index: dict[str, str] = field(default_factory=dict)

    def add(self, spec: CommandSpec) -> None:
        """Register a command.

        Raises:
            RegistryError: The name or an alias is already used.
        """
        for item in spec.names:
            owner = self._index.get(item)
            if owner is not None:
                raise RegistryError(f"'{item}' is already used by '{owner}'")
        self.commands[spec.name] = spec
        for item in spec.names:
            self._index[item] = spec.name

    def remove(self, name: str) -> CommandSpec | None:
        """Unregister a command by name."""
        spec = self.commands.pop(name, None)
        if spec is not None:
            for item in spec.names:
                self._index.pop(item, None)
        return spec

    def remove_plugin(self, plugin: str) -> list[CommandSpec]:
        """Unregister every command of a plugin."""
        removed = [spec for spec in self.commands.values() if spec.plugin == plugin]
        for spec in removed:
            self.remove(spec.name)
        return removed

    def resolve(self, name: str) -> CommandSpec | None:
        """Find a command by name or alias."""
        key = self._index.get(name.lower())
        return self.commands.get(key) if key else None

    def all(self) -> list[CommandSpec]:
        """Every command sorted by category then name."""
        return sorted(self.commands.values(), key=lambda spec: (spec.category, spec.name))

    def by_category(self, include_hidden: bool = False) -> dict[str, list[CommandSpec]]:
        """Commands grouped by category."""
        groups: dict[str, list[CommandSpec]] = {}
        for spec in self.all():
            if spec.hidden and not include_hidden:
                continue
            groups.setdefault(spec.category, []).append(spec)
        return groups

    def search(self, query: str, lang: str = "en") -> list[CommandSpec]:
        """Commands whose name, alias or description contains ``query``."""
        needle = query.lower()
        return [
            spec
            for spec in self.all()
            if any(needle in item for item in spec.names)
            or needle in spec.description.lower()
            or needle in spec.description_fa
        ]

    def suggest(self, name: str, limit: int = 3) -> list[str]:
        """Closest known names for a mistyped command."""
        return difflib.get_close_matches(name.lower(), list(self._index), n=limit, cutoff=0.6)
