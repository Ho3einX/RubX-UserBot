"""Default values of runtime preferences and their validation rules.

Preferences live in the database and can be changed at runtime with
``.config``. Each entry of :data:`PREFERENCES` describes one key: its default,
its type and the allowed range or choices.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

__all__ = ["PREFERENCES", "PrefSpec", "validate_pref"]


@dataclass(frozen=True)
class PrefSpec:
    """Description of one runtime preference."""

    default: Any
    kind: type
    choices: tuple[Any, ...] = ()
    minimum: float | None = None
    maximum: float | None = None
    secret: bool = False
    description: str = ""


PREFERENCES: dict[str, PrefSpec] = {
    "prefixes": PrefSpec(["."], list, description="Command prefixes"),
    "language": PrefSpec("fa", str, choices=("fa", "en"), description="Interface language"),
    "theme": PrefSpec("boxed", str, choices=("boxed", "minimal", "plain"), description="Output style"),
    "edit_responses": PrefSpec(True, bool, description="Edit the owner's command message with the answer"),
    "command_timeout": PrefSpec(120, int, minimum=5, maximum=3600, description="Seconds before a command is cancelled"),
    "timezone": PrefSpec("Asia/Tehran", str, description="Time zone for .time, .date and schedules"),
    "confirm_timeout": PrefSpec(60, int, minimum=10, maximum=600, description="Seconds a confirmation stays valid"),
    "external_services": PrefSpec(True, bool, description="Allow optional external HTTP services"),
    "automation_enabled": PrefSpec(False, bool, description="Master switch of the automation engine"),
    "automation_hourly_limit": PrefSpec(30, int, minimum=1, maximum=300, description="Automatic messages per hour"),
    "automation_chat_limit": PrefSpec(
        5, int, minimum=1, maximum=60, description="Automatic messages per chat per hour"
    ),
    "max_jobs": PrefSpec(100, int, minimum=1, maximum=1000, description="Active scheduled jobs allowed"),
    "max_upload_mb": PrefSpec(50, int, minimum=1, maximum=2000, description="Largest file the media commands send"),
    "public_cooldown": PrefSpec(
        5, int, minimum=0, maximum=3600, description="Seconds between public commands per user"
    ),
    "log_chat_errors": PrefSpec(True, bool, description="Show error ids in chat when a command fails"),
}


def validate_pref(key: str, value: Any) -> Any:
    """Validate and coerce ``value`` for preference ``key``.

    Strings are coerced to the preference type, so ``"true"`` becomes ``True``
    and ``"., !"`` becomes ``[".", "!"]`` for list preferences.

    Raises:
        KeyError: Unknown preference.
        ValueError: The value is invalid for the preference.
    """
    spec = PREFERENCES[key]
    coerced = _coerce(spec, value)
    if spec.choices and coerced not in spec.choices:
        raise ValueError(f"{key} must be one of {', '.join(map(str, spec.choices))}")
    if isinstance(coerced, (int, float)) and not isinstance(coerced, bool):
        if spec.minimum is not None and coerced < spec.minimum:
            raise ValueError(f"{key} must be at least {spec.minimum}")
        if spec.maximum is not None and coerced > spec.maximum:
            raise ValueError(f"{key} must be at most {spec.maximum}")
    if key == "prefixes":
        _check_prefixes(coerced)
    if key == "timezone":
        _check_timezone(coerced)
    return coerced


def _coerce(spec: PrefSpec, value: Any) -> Any:
    """Convert ``value`` to the type of ``spec``."""
    if spec.kind is bool:
        if isinstance(value, bool):
            return value
        text = str(value).strip().lower()
        if text in ("1", "true", "yes", "on", "y"):
            return True
        if text in ("0", "false", "no", "off", "n"):
            return False
        raise ValueError("expected on/off")
    if spec.kind is int:
        if isinstance(value, bool):
            raise ValueError("expected a number")
        try:
            return int(str(value).strip())
        except ValueError:
            raise ValueError("expected a whole number") from None
    if spec.kind is list:
        if isinstance(value, list):
            return [str(item) for item in value]
        return [part for part in (piece.strip() for piece in str(value).replace(",", " ").split()) if part]
    return str(value).strip()


def _check_prefixes(prefixes: list[str]) -> None:
    """Prefixes must be 1 to 3 non-alphanumeric, non-space characters, at most five of them."""
    if not prefixes or len(prefixes) > 5:
        raise ValueError("between 1 and 5 prefixes are required")
    for prefix in prefixes:
        if not 1 <= len(prefix) <= 3 or any(char.isalnum() or char.isspace() for char in prefix):
            raise ValueError(f"invalid prefix: {prefix!r}")


def _check_timezone(name: str) -> None:
    """The time zone must be known to :mod:`zoneinfo`."""
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError(f"unknown time zone: {name}") from None
