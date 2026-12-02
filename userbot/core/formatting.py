"""Rendering helpers for chat output: themes, sections, sizes and durations."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

__all__ = [
    "Formatter",
    "code_block",
    "human_bytes",
    "human_duration",
    "parse_duration",
    "truncate",
]

MAX_MESSAGE = 3900

_THEMES = {
    "boxed": {"head": "╭─ **{title}**", "line": "│ {text}", "end": "╰─", "bullet": "•"},
    "minimal": {"head": "**{title}**", "line": "{text}", "end": "", "bullet": "-"},
    "plain": {"head": "{title}", "line": "{text}", "end": "", "bullet": "-"},
}


class Formatter:
    """Builds chat messages in the selected theme (``boxed``, ``minimal`` or ``plain``)."""

    def __init__(self, theme: str = "boxed") -> None:
        self.theme = theme if theme in _THEMES else "boxed"
        self._style = _THEMES[self.theme]

    def section(self, title: str, lines: Iterable[str] = ()) -> str:
        """A titled block of lines."""
        body = [self._style["line"].format(text=line) for line in lines]
        parts = [self._style["head"].format(title=title), *body]
        if self._style["end"] and body:
            parts.append(self._style["end"])
        return "\n".join(parts)

    def kv(self, pairs: Iterable[tuple[str, Any]]) -> list[str]:
        """``key: value`` lines, skipping ``None`` values."""
        return [f"{self._style['bullet']} {key}: {value}" for key, value in pairs if value is not None and value != ""]

    def bullets(self, items: Iterable[Any]) -> list[str]:
        """Bulleted lines."""
        return [f"{self._style['bullet']} {item}" for item in items]

    def block(self, title: str, pairs: Iterable[tuple[str, Any]]) -> str:
        """A section of key/value lines."""
        return self.section(title, self.kv(pairs))


def code_block(text: str) -> str:
    """Wrap raw text in a fenced code block so Markdown parsing leaves it alone."""
    safe = text.replace("```", "'''")
    return f"```\n{safe}\n```"


def truncate(text: str, limit: int = MAX_MESSAGE) -> str:
    """Cut ``text`` to ``limit`` characters, marking the cut."""
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 1)] + "…"


def human_bytes(size: float | int | None) -> str:
    """``1536`` -> ``1.5 KB``."""
    if size is None:
        return "?"
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} TB"


def human_duration(seconds: float) -> str:
    """``3725`` -> ``1h 2m 5s``."""
    total = int(max(0, seconds))
    days, rem = divmod(total, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, secs = divmod(rem, 60)
    parts = [f"{value}{unit}" for value, unit in ((days, "d"), (hours, "h"), (minutes, "m")) if value]
    if secs or not parts:
        parts.append(f"{secs}s")
    return " ".join(parts)


_UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}
_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")


def parse_duration(text: str) -> int:
    """Parse ``90``, ``10m``, ``1h30m``, ``2d`` into seconds.

    Raises:
        ValueError: The text is not a positive duration.
    """
    value = text.strip().lower().translate(_DIGITS)
    if not value:
        raise ValueError("empty duration")
    if value.isdigit():
        seconds = int(value)
    else:
        seconds = 0
        number = ""
        for char in value:
            if char.isdigit():
                number += char
            elif char in _UNITS and number:
                seconds += int(number) * _UNITS[char]
                number = ""
            else:
                raise ValueError(f"invalid duration: {text!r}")
        if number:
            raise ValueError(f"missing unit in duration: {text!r}")
    if seconds <= 0:
        raise ValueError("duration must be positive")
    return seconds
