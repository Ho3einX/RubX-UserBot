"""Structured logging: colored console output, rotating files, secret redaction and error tracking."""

from __future__ import annotations

import logging
import re
import time
import traceback
from collections import deque
from dataclasses import dataclass
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, ClassVar

__all__ = [
    "ErrorRecord",
    "ErrorTracker",
    "RedactingFilter",
    "SecretRegistry",
    "describe_exception",
    "secrets",
    "set_level",
    "setup_logging",
    "tail",
]

LOG_FORMAT = "%(asctime)s %(levelname)-8s %(name)s: %(message)s"
LOG_FILE = "userbot.log"

_PATTERNS = (
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.DOTALL),
    re.compile(
        r"(?i)(\"?(?:auth|private_key|password|pass_key|phone_code|phone_code_hash|session|token)\"?\s*[:=]\s*)"
        r"(\"[^\"]*\"|'[^']*'|[^\s,}]+)"
    ),
)


class SecretRegistry:
    """Exact secret values that must never appear in logs or chat output."""

    def __init__(self) -> None:
        self._values: set[str] = set()

    def add(self, value: str | None) -> None:
        """Register a secret; short values are ignored to avoid redacting common words."""
        if value and len(value) >= 8:
            self._values.add(value)

    def clear(self) -> None:
        """Forget every registered secret."""
        self._values.clear()

    def redact(self, text: str) -> str:
        """Replace registered secrets and secret-looking fields in ``text``."""
        for value in self._values:
            if value in text:
                text = text.replace(value, "***")
        text = _PATTERNS[0].sub("***PRIVATE KEY***", text)
        return _PATTERNS[1].sub(lambda match: f"{match.group(1)}***", text)


secrets = SecretRegistry()


class RedactingFilter(logging.Filter):
    """Redacts secrets from every record before it is formatted."""

    def __init__(self, registry: SecretRegistry | None = None) -> None:
        super().__init__()
        self.registry = registry or secrets

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        redacted = self.registry.redact(message)
        if redacted != message:
            record.msg = redacted
            record.args = None
        if record.exc_info and record.exc_info[1] is not None:
            text = "".join(traceback.format_exception(*record.exc_info))
            record.exc_text = self.registry.redact(text)
            record.exc_info = None
        return True


@dataclass
class ErrorRecord:
    """A logged error kept in memory for ``.errors`` and ``.health``."""

    id: int
    time: float
    logger: str
    message: str
    exc_type: str | None


class ErrorTracker(logging.Handler):
    """Keeps the newest ERROR and CRITICAL records and counts them by logger."""

    def __init__(self, capacity: int = 50) -> None:
        super().__init__(level=logging.ERROR)
        self.records: deque[ErrorRecord] = deque(maxlen=capacity)
        self.counts: dict[str, int] = {}
        self._next_id = 1

    def emit(self, record: logging.LogRecord) -> None:
        exc_type = None
        if record.exc_info and record.exc_info[0] is not None:
            exc_type = record.exc_info[0].__name__
        elif record.exc_text:
            exc_type = record.exc_text.strip().splitlines()[-1].split(":", 1)[0]
        self.records.append(
            ErrorRecord(self._next_id, record.created, record.name, secrets.redact(record.getMessage()), exc_type)
        )
        self._next_id += 1
        category = record.name.split(".")[1] if record.name.count(".") >= 1 else record.name
        self.counts[category] = self.counts.get(category, 0) + 1

    def recent(self, limit: int = 10) -> list[ErrorRecord]:
        """Newest errors first."""
        return list(reversed(self.records))[:limit]

    def since(self, seconds: float) -> int:
        """Number of kept errors within the last ``seconds``."""
        cutoff = time.time() - seconds
        return sum(1 for item in self.records if item.time >= cutoff)

    def clear(self) -> None:
        """Forget kept errors."""
        self.records.clear()
        self.counts.clear()


def _console_handler(use_rich: bool) -> logging.Handler:
    """A Rich handler when available, else a stream handler with ANSI level colors."""
    if use_rich:
        try:
            from rich.logging import RichHandler

            return RichHandler(rich_tracebacks=False, show_path=False, markup=False)
        except ImportError:
            pass
    handler = logging.StreamHandler()
    handler.setFormatter(_ColorFormatter(LOG_FORMAT))
    return handler


class _ColorFormatter(logging.Formatter):
    """Colors the level name with ANSI codes."""

    COLORS: ClassVar[dict[str, str]] = {"DEBUG": "36", "INFO": "32", "WARNING": "33", "ERROR": "31", "CRITICAL": "35"}

    def format(self, record: logging.LogRecord) -> str:
        text = super().format(record)
        color = self.COLORS.get(record.levelname)
        return f"\033[{color}m{text}\033[0m" if color else text


def setup_logging(
    level: str = "INFO",
    log_dir: Path | None = None,
    use_rich: bool = True,
    max_bytes: int = 2_000_000,
    backups: int = 5,
) -> ErrorTracker:
    """Configure the ``userbot`` and ``rubx`` loggers.

    Returns:
        The :class:`ErrorTracker` attached to the root of both loggers.
    """
    tracker = ErrorTracker()
    redactor = RedactingFilter()
    handlers: list[logging.Handler] = [_console_handler(use_rich)]
    if log_dir is not None:
        log_dir.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
            log_dir / LOG_FILE, maxBytes=max_bytes, backupCount=backups, encoding="utf-8"
        )
        file_handler.setFormatter(logging.Formatter(LOG_FORMAT))
        handlers.append(file_handler)
    handlers.append(tracker)
    for handler in handlers:
        handler.addFilter(redactor)
    for name in ("userbot", "rubx"):
        target = logging.getLogger(name)
        for existing in list(target.handlers):
            target.removeHandler(existing)
        for handler in handlers:
            target.addHandler(handler)
        target.setLevel(level)
        target.propagate = False
    return tracker


def set_level(level: str) -> None:
    """Change the level of the userbot and RubX loggers at runtime."""
    for name in ("userbot", "rubx"):
        logging.getLogger(name).setLevel(level)


def tail(path: Path, lines: int = 30) -> list[str]:
    """Last ``lines`` lines of a text file, redacted; empty when the file is missing."""
    if not path.is_file():
        return []
    with path.open("rb") as handle:
        handle.seek(0, 2)
        size = handle.tell()
        block = min(size, 64_000)
        handle.seek(size - block)
        data = handle.read().decode("utf-8", errors="replace")
    return [secrets.redact(line) for line in data.splitlines()[-lines:]]


def describe_exception(error: BaseException) -> dict[str, Any]:
    """Short, redacted description of an exception."""
    return {"type": type(error).__name__, "message": secrets.redact(str(error))[:300]}
