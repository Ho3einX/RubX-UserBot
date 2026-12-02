"""Typed records stored in the database."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields
from typing import Any, ClassVar

__all__ = [
    "LOCK_TYPES",
    "GroupSettings",
    "Job",
    "MemberWarning",
    "ModLog",
    "Note",
    "Report",
    "Rule",
]

LOCK_TYPES = ("links", "forward", "photo", "video", "gif", "sticker", "voice", "music", "file", "poll", "text")


@dataclass
class Note:
    """A saved note."""

    id: int
    name: str
    content: str
    created_at: float
    updated_at: float


@dataclass
class Job:
    """A scheduled job: a message, a reminder or an automation task."""

    id: int
    kind: str
    chat_guid: str
    payload: dict[str, Any]
    next_run: float
    interval: float | None
    daily_time: str | None
    enabled: bool
    dedupe_key: str
    run_count: int = 0
    fail_count: int = 0
    last_run: float | None = None
    last_error: str | None = None
    created_at: float = 0.0

    @property
    def recurring(self) -> bool:
        """Whether the job repeats."""
        return bool(self.interval) or bool(self.daily_time)

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> Job:
        """Build a job from a database row."""
        return cls(
            id=int(row["id"]),
            kind=row["kind"],
            chat_guid=row["chat_guid"],
            payload=json.loads(row["payload"] or "{}"),
            next_run=float(row["next_run"]),
            interval=row["interval"],
            daily_time=row["daily_time"],
            enabled=bool(row["enabled"]),
            dedupe_key=row["dedupe_key"],
            run_count=int(row["run_count"]),
            fail_count=int(row["fail_count"]),
            last_run=row["last_run"],
            last_error=row["last_error"],
            created_at=float(row["created_at"]),
        )


@dataclass
class Rule:
    """An automation rule (auto reply, group filter, auto save, auto forward)."""

    id: int
    kind: str
    scope: str
    chat_guid: str | None
    trigger: str
    match_type: str
    response: str
    target_guid: str | None
    enabled: bool
    cooldown: float
    hits: int = 0
    last_hit: float | None = None
    created_at: float = 0.0

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> Rule:
        """Build a rule from a database row."""
        return cls(
            id=int(row["id"]),
            kind=row["kind"],
            scope=row["scope"],
            chat_guid=row["chat_guid"],
            trigger=row["trigger"],
            match_type=row["match_type"],
            response=row["response"],
            target_guid=row["target_guid"],
            enabled=bool(row["enabled"]),
            cooldown=float(row["cooldown"]),
            hits=int(row["hits"]),
            last_hit=row["last_hit"],
            created_at=float(row["created_at"]),
        )


@dataclass
class MemberWarning:
    """A persistent warning given to a group member."""

    id: int
    chat_guid: str
    user_guid: str
    reason: str
    actor_guid: str | None
    created_at: float


@dataclass
class ModLog:
    """One moderation action."""

    id: int
    chat_guid: str
    action: str
    target_guid: str | None
    reason: str
    actor: str
    created_at: float


@dataclass
class Report:
    """An internal moderation report raised by a group member for the admins."""

    id: int
    chat_guid: str
    reporter_guid: str
    target_guid: str | None
    message_id: str | None
    reason: str
    status: str
    created_at: float


@dataclass
class GroupSettings:
    """Per-group moderation and greeting settings.

    Every field has a safe default: moderation is off until ``mod_enabled``
    is switched on by the owner.
    """

    mod_enabled: bool = False
    antiflood: bool = False
    flood_limit: int = 6
    flood_window: int = 10
    flood_action: str = "mute"
    antispam: bool = False
    repeat_limit: int = 3
    antilink: bool = False
    antiforward: bool = False
    antibot: bool = False
    word_filter: bool = False
    filters_enabled: bool = False
    reports_enabled: bool = False
    welcome_enabled: bool = False
    welcome: str = ""
    goodbye_enabled: bool = False
    goodbye: str = ""
    rules: str = ""
    warn_limit: int = 3
    warn_action: str = "ban"
    mute_duration: int = 600
    locks: list[str] = field(default_factory=list)
    saved_default_access: list[str] = field(default_factory=list)

    EDITABLE: ClassVar[dict[str, tuple[int, int]]] = {
        "flood_limit": (2, 50),
        "flood_window": (2, 300),
        "repeat_limit": (2, 20),
        "warn_limit": (1, 20),
        "mute_duration": (30, 7 * 86400),
    }
    CHOICES: ClassVar[dict[str, tuple[str, ...]]] = {
        "flood_action": ("delete", "warn", "mute"),
        "warn_action": ("ban", "mute", "kick"),
    }

    def to_json(self) -> str:
        """Serialise to JSON."""
        return json.dumps(asdict(self), ensure_ascii=False)

    @classmethod
    def from_json(cls, text: str | None) -> GroupSettings:
        """Parse stored JSON, ignoring unknown keys and invalid values."""
        settings = cls()
        if not text:
            return settings
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return settings
        if not isinstance(data, dict):
            return settings
        for item in fields(cls):
            if item.name in data:
                value = data[item.name]
                default = getattr(settings, item.name)
                if isinstance(default, bool) and isinstance(value, bool):
                    setattr(settings, item.name, value)
                elif isinstance(default, int) and not isinstance(default, bool) and isinstance(value, int):
                    setattr(settings, item.name, value)
                elif isinstance(default, str) and isinstance(value, str):
                    setattr(settings, item.name, value)
                elif isinstance(default, list) and isinstance(value, list):
                    setattr(settings, item.name, [str(part) for part in value])
        return settings

    def set_option(self, key: str, raw: str) -> Any:
        """Set an editable numeric or choice option from text; returns the new value.

        Raises:
            KeyError: The option is not editable this way.
            ValueError: The value is out of range or not a valid choice.
        """
        if key in self.EDITABLE:
            low, high = self.EDITABLE[key]
            try:
                number = int(raw)
            except ValueError:
                raise ValueError("expected a whole number") from None
            if not low <= number <= high:
                raise ValueError(f"{key} must be between {low} and {high}")
            setattr(self, key, number)
            return number
        if key in self.CHOICES:
            value = raw.strip().lower()
            if value not in self.CHOICES[key]:
                raise ValueError(f"{key} must be one of {', '.join(self.CHOICES[key])}")
            setattr(self, key, value)
            return value
        raise KeyError(key)
