"""Start-up settings read from the environment, an optional ``.env`` file and ``config.json``.

Start-up settings decide where files live and how the RubX client is built.
They never change while the bot runs; runtime preferences (prefixes,
language, ...) live in the database instead, see :mod:`userbot.config.defaults`.

Precedence, highest first: process environment, ``.env``, ``config.json``,
built-in defaults. Secrets (the string session) are only read from the
environment or ``.env``, never from ``config.json``.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

__all__ = ["ENV_PREFIX", "Settings", "load_settings", "parse_env_file"]

ENV_PREFIX = "RUBX_USERBOT_"

_JSON_KEYS = (
    "session_name",
    "phone_number",
    "language",
    "prefixes",
    "log_level",
    "platform",
    "proxy",
    "external_services",
    "max_concurrency",
    "http_timeout",
)


@dataclass(frozen=True)
class Settings:
    """Immutable start-up settings.

    Attributes:
        base_dir: Root directory holding ``storage/`` and ``logs/``.
        session_name: Name of the RubX SQLite session file (without ``.rp``).
        session_string: A RubX ``StringSession`` string; when set it is used
            instead of the session file. Never logged.
        phone_number: Phone number offered to the login prompt.
        language: Initial interface language (``fa`` or ``en``).
        prefixes: Initial command prefixes.
        log_level: Root log level name.
        platform: RubX platform emulation, ``PWA`` or ``Android``.
        proxy: Optional proxy URL for RubX.
        external_services: Whether optional external HTTP services may be used.
        max_concurrency: Updates processed at the same time.
        http_timeout: Timeout in seconds for external HTTP services.
    """

    base_dir: Path
    session_name: str = "userbot"
    session_string: str | None = field(default=None, repr=False)
    phone_number: str | None = field(default=None, repr=False)
    language: str = "fa"
    prefixes: tuple[str, ...] = (".",)
    log_level: str = "INFO"
    platform: str = "PWA"
    proxy: str | None = field(default=None, repr=False)
    external_services: bool = True
    max_concurrency: int = 32
    http_timeout: float = 15.0

    @property
    def storage_dir(self) -> Path:
        """Directory for sessions, downloads, cache, backups and plugins."""
        return self.base_dir / "storage"

    @property
    def sessions_dir(self) -> Path:
        """Directory of RubX session files."""
        return self.storage_dir / "sessions"

    @property
    def downloads_dir(self) -> Path:
        """Directory media commands download into and upload from."""
        return self.storage_dir / "downloads"

    @property
    def cache_dir(self) -> Path:
        """Directory for temporary converted files."""
        return self.storage_dir / "cache"

    @property
    def backups_dir(self) -> Path:
        """Directory of database backups and exports."""
        return self.storage_dir / "backups"

    @property
    def plugins_dir(self) -> Path:
        """Directory of approved third-party plugins."""
        return self.storage_dir / "plugins"

    @property
    def log_dir(self) -> Path:
        """Directory of rotating log files."""
        return self.base_dir / "logs"

    @property
    def db_path(self) -> Path:
        """Path of the userbot database."""
        return self.storage_dir / "userbot.db"

    @property
    def session_path(self) -> Path:
        """Path (without suffix) handed to RubX for the SQLite session."""
        return self.sessions_dir / self.session_name

    def ensure_dirs(self) -> None:
        """Create every storage directory, with owner-only permissions for sessions."""
        for path in (
            self.storage_dir,
            self.sessions_dir,
            self.downloads_dir,
            self.cache_dir,
            self.backups_dir,
            self.plugins_dir,
            self.log_dir,
        ):
            path.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(self.sessions_dir, 0o700)
        except OSError:
            pass


def parse_env_file(path: Path) -> dict[str, str]:
    """Parse a minimal ``KEY=VALUE`` file. Blank lines and lines starting with ``#`` are skipped.

    Values may be wrapped in single or double quotes.
    """
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        values[key.strip()] = value
    return values


def _as_bool(value: Any) -> bool:
    """Interpret common truthy strings."""
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("1", "true", "yes", "on")


def _as_prefixes(value: Any) -> tuple[str, ...]:
    """Split a comma or space separated prefix list."""
    items = [str(item) for item in value] if isinstance(value, (list, tuple)) else str(value).replace(",", " ").split()
    return tuple(item for item in items if item) or (".",)


def load_settings(
    base_dir: Path | str | None = None,
    environ: Mapping[str, str] | None = None,
) -> Settings:
    """Build :class:`Settings` from defaults, ``config.json``, ``.env`` and the environment.

    Args:
        base_dir: Project root; defaults to ``RUBX_USERBOT_HOME`` or the current directory.
        environ: Environment mapping, ``os.environ`` by default.

    Raises:
        ValueError: A value is invalid (unknown language or platform, bad number).
    """
    env = dict(os.environ if environ is None else environ)
    root = Path(base_dir or env.get(f"{ENV_PREFIX}HOME") or Path.cwd()).resolve()
    merged: dict[str, Any] = {}
    config_file = root / "config.json"
    if config_file.is_file():
        data = json.loads(config_file.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("config.json must contain an object")
        merged.update({key: data[key] for key in _JSON_KEYS if key in data})
    file_env = parse_env_file(root / ".env")
    for source in (file_env, env):
        for key, value in source.items():
            if key.startswith(ENV_PREFIX):
                merged[key[len(ENV_PREFIX) :].lower()] = value
    return _build(root, merged)


def _build(root: Path, values: dict[str, Any]) -> Settings:
    """Validate merged raw values and create the settings object."""
    language = str(values.get("lang", values.get("language", "fa"))).lower()
    if language not in ("fa", "en"):
        raise ValueError("language must be 'fa' or 'en'")
    platform = str(values.get("platform", "PWA"))
    if platform.lower() not in ("pwa", "android"):
        raise ValueError("platform must be 'PWA' or 'Android'")
    log_level = str(values.get("log_level", "INFO")).upper()
    if log_level not in ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"):
        raise ValueError("log_level must be a standard level name")
    try:
        max_concurrency = max(1, min(256, int(values.get("max_concurrency", 32))))
        http_timeout = max(1.0, min(120.0, float(values.get("http_timeout", 15.0))))
    except (TypeError, ValueError):
        raise ValueError("max_concurrency and http_timeout must be numbers") from None
    session_name = str(values.get("session", values.get("session_name", "userbot")))
    if not session_name or any(char in session_name for char in "/\\") or session_name.startswith("."):
        raise ValueError("session name must be a plain file name")
    return Settings(
        base_dir=root,
        session_name=session_name,
        session_string=values.get("session_string") or None,
        phone_number=values.get("phone") or values.get("phone_number") or None,
        language=language,
        prefixes=_as_prefixes(values.get("prefixes", ".")),
        log_level=log_level,
        platform="Android" if platform.lower() == "android" else "PWA",
        proxy=values.get("proxy") or None,
        external_services=_as_bool(values.get("external", values.get("external_services", True))),
        max_concurrency=max_concurrency,
        http_timeout=http_timeout,
    )
