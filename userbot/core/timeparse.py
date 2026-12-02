"""Parsing of user-supplied times: durations, clock times and dates."""

from __future__ import annotations

import re
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from userbot.core.formatting import parse_duration

__all__ = ["TimeParseError", "format_time", "parse_when"]

_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")
_CLOCK = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")
_DATE_TIME = re.compile(r"^(\d{4})-(\d{2})-(\d{2})[ T]([01]?\d|2[0-3]):([0-5]\d)$")


class TimeParseError(ValueError):
    """The text is not a recognised time."""


def parse_when(text: str, tz_name: str, now: float | None = None) -> float:
    """Turn ``10m``, ``1h30m``, ``21:30`` (next occurrence) or ``2026-12-31 23:00`` into a timestamp.

    Raises:
        TimeParseError: Unrecognised text or a time in the past.
    """
    value = text.strip().translate(_DIGITS)
    moment = time.time() if now is None else now
    tz = ZoneInfo(tz_name)
    clock = _CLOCK.match(value)
    if clock:
        local = datetime.fromtimestamp(moment, tz)
        target = local.replace(hour=int(clock.group(1)), minute=int(clock.group(2)), second=0, microsecond=0)
        if target.timestamp() <= moment:
            target = (target + timedelta(days=1)).replace(hour=int(clock.group(1)), minute=int(clock.group(2)))
        return target.timestamp()
    full = _DATE_TIME.match(value)
    if full:
        year, month, day, hour, minute = (int(part) for part in full.groups())
        try:
            stamp = datetime(year, month, day, hour, minute, tzinfo=tz).timestamp()
        except ValueError as error:
            raise TimeParseError(str(error)) from error
        if stamp <= moment:
            raise TimeParseError("time is in the past")
        return stamp
    try:
        return moment + parse_duration(value)
    except ValueError as error:
        raise TimeParseError(str(error)) from error


def format_time(stamp: float | None, tz_name: str, pattern: str = "%Y-%m-%d %H:%M") -> str:
    """Format a timestamp in the given time zone; ``-`` for missing values."""
    if not stamp:
        return "-"
    try:
        return datetime.fromtimestamp(float(stamp), ZoneInfo(tz_name)).strftime(pattern)
    except (ValueError, OSError, OverflowError):
        return "-"
