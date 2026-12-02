"""Permission levels used by commands and the dispatcher."""

from __future__ import annotations

from enum import IntEnum

__all__ = ["Level", "parse_level"]


class Level(IntEnum):
    """Who may run a command. Higher values are more privileged.

    ``OWNER`` is the logged-in account itself. ``SUDO`` users are trusted
    accounts the owner granted explicitly. ``PUBLIC`` means anyone in a chat
    where the command is enabled for the public.
    """

    PUBLIC = 0
    SUDO = 1
    OWNER = 2


def parse_level(value: str | int) -> Level:
    """Convert ``"owner"``, ``"sudo"``, ``"public"`` or a number into a :class:`Level`.

    Raises:
        ValueError: The value names no level.
    """
    if isinstance(value, int):
        return Level(value)
    text = value.strip().lower()
    if text.isdigit():
        return Level(int(text))
    try:
        return Level[text.upper()]
    except KeyError:
        raise ValueError(f"unknown permission level: {value!r}") from None
