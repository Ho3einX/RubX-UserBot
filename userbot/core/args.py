"""Command argument parsing with quotes, flags and Persian-friendly input."""

from __future__ import annotations

import shlex
from dataclasses import dataclass, field

__all__ = ["ParsedArgs", "UsageError", "parse_args", "split_command"]

_QUOTE_MAP = str.maketrans({"«": '"', "»": '"', "“": '"', "”": '"', "‘": "'", "’": "'"})
_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


class UsageError(Exception):
    """The command was called with invalid arguments; the usage line is shown."""


@dataclass
class ParsedArgs:
    """Arguments of one command call.

    Attributes:
        raw: Everything after the command name, untouched.
        args: Positional arguments (quotes honoured, ``--flags`` removed).
        flags: ``--name`` (``True``) and ``--name=value`` flags.
    """

    raw: str = ""
    args: list[str] = field(default_factory=list)
    flags: dict[str, str | bool] = field(default_factory=dict)

    def __len__(self) -> int:
        return len(self.args)

    def get(self, index: int, default: str | None = None) -> str | None:
        """Positional argument ``index`` or ``default``."""
        return self.args[index] if 0 <= index < len(self.args) else default

    def rest(self, start: int = 0) -> str:
        """Positional arguments from ``start`` joined by spaces."""
        return " ".join(self.args[start:])

    def text_after(self, count: int) -> str:
        """The raw text after the first ``count`` whitespace-separated words, keeping formatting."""
        remaining = self.raw.strip()
        for _ in range(count):
            parts = remaining.split(None, 1)
            remaining = parts[1] if len(parts) > 1 else ""
        return remaining

    def int(
        self, index: int, default: int | None = None, minimum: int | None = None, maximum: int | None = None
    ) -> int:
        """Positional argument ``index`` as an integer within bounds.

        Raises:
            UsageError: Missing (without default), not a number or out of range.
        """
        value = self.get(index)
        if value is None:
            if default is None:
                raise UsageError(f"argument {index + 1} is required")
            return default
        try:
            number = int(value.translate(_DIGITS))
        except ValueError:
            raise UsageError(f"{value!r} is not a whole number") from None
        if minimum is not None and number < minimum:
            raise UsageError(f"{number} is below {minimum}")
        if maximum is not None and number > maximum:
            raise UsageError(f"{number} is above {maximum}")
        return number

    def flag(self, name: str) -> bool:
        """Whether ``--name`` was given."""
        return bool(self.flags.get(name))


def split_command(text: str, prefixes: list[str] | tuple[str, ...]) -> tuple[str, str, str] | None:
    """Split ``".name rest"`` into ``(prefix, name, rest)``.

    The longest matching prefix wins. Returns ``None`` when the text is not a
    command: no prefix, an empty name, or a name with punctuation (so ``...``
    and ``.5`` are ignored).
    """
    stripped = text.lstrip()
    for prefix in sorted(prefixes, key=len, reverse=True):
        if not stripped.startswith(prefix):
            continue
        body = stripped[len(prefix) :]
        if not body or body[0].isspace():
            return None
        head, _, rest = body.partition(" ")
        if "\n" in head:
            head, _, extra = head.partition("\n")
            rest = extra + (" " + rest if rest else "")
        name = head.lower()
        if not name or not all(char.isalnum() or char == "_" for char in name):
            return None
        if name.isdigit():
            return None
        return prefix, name, rest
    return None


def parse_args(raw: str) -> ParsedArgs:
    """Parse the argument text of a command.

    Double and single quotes (also «» and curly quotes) group words; Persian
    digits are kept as typed (``ParsedArgs.int`` converts them). Unbalanced
    quotes fall back to whitespace splitting.
    """
    normalized = raw.translate(_QUOTE_MAP)
    try:
        tokens = shlex.split(normalized, posix=True)
    except ValueError:
        tokens = normalized.split()
    args: list[str] = []
    flags: dict[str, str | bool] = {}
    for token in tokens:
        if token.startswith("--") and len(token) > 2 and token[2].isalpha():
            name, sep, value = token[2:].partition("=")
            flags[name.lower()] = value if sep else True
        else:
            args.append(token)
    return ParsedArgs(raw=raw, args=args, flags=flags)
