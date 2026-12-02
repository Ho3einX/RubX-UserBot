"""Runtime preferences and the permission service."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from userbot.config.defaults import PREFERENCES, validate_pref
from userbot.config.permissions import Level

if TYPE_CHECKING:
    from rubx.types import Update

    from userbot.database.repo import PrefRepo, SudoRepo

__all__ = ["PermissionService", "Preferences"]


class Preferences:
    """Typed runtime preferences: database values over built-in defaults."""

    def __init__(self, repo: PrefRepo, seed: dict[str, Any] | None = None) -> None:
        self.repo = repo
        self.seed = dict(seed or {})
        self._values: dict[str, Any] = {}

    async def load(self) -> None:
        """Read stored values; invalid stored values fall back to defaults."""
        stored = await self.repo.all()
        values: dict[str, Any] = {}
        for key in PREFERENCES:
            source = stored.get(key, self.seed.get(key, PREFERENCES[key].default))
            try:
                values[key] = validate_pref(key, source)
            except (ValueError, KeyError):
                values[key] = PREFERENCES[key].default
        self._values = values

    def get(self, key: str) -> Any:
        """Current value of ``key``."""
        if key in self._values:
            return self._values[key]
        return PREFERENCES[key].default

    def all(self) -> dict[str, Any]:
        """Every preference with its current value."""
        return {key: self.get(key) for key in PREFERENCES}

    async def set(self, key: str, value: Any) -> Any:
        """Validate, store and apply a value; returns the stored value.

        Raises:
            KeyError: Unknown preference.
            ValueError: Invalid value.
        """
        coerced = validate_pref(key, value)
        await self.repo.set(key, coerced)
        self._values[key] = coerced
        return coerced

    async def reset(self, key: str) -> Any:
        """Restore the default of ``key``."""
        if key not in PREFERENCES:
            raise KeyError(key)
        await self.repo.delete(key)
        self._values[key] = PREFERENCES[key].default
        return self._values[key]


class PermissionService:
    """Decides the permission level of a message author."""

    def __init__(self) -> None:
        self.sudo: dict[str, Level] = {}

    async def load(self, repo: SudoRepo) -> None:
        """Read sudo grants from the database."""
        self.sudo = {guid: Level(level) for guid, level in (await repo.all()).items()}

    def level_of(self, update: Update) -> Level:
        """``OWNER`` for the account's own messages, the granted level for sudo users, else ``PUBLIC``."""
        if update.is_me:
            return Level.OWNER
        author = update.author_guid
        if isinstance(author, str):
            level = self.sudo.get(author)
            if level is not None:
                return min(level, Level.SUDO)
        return Level.PUBLIC
