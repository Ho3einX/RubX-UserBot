"""Translations: Persian (default) and English user-facing strings.

Strings live in ``userbot/locales/<lang>.json`` as flat ``key -> text``
maps. Third-party plugins can add their own strings with ``PLUGIN_STRINGS``.
Lookups fall back to English, then to the key itself, so a missing string is
visible but never fatal.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

__all__ = ["DEFAULT_LANGUAGE", "LANGUAGES", "LOCALES_DIR", "Translator"]

logger = logging.getLogger(__name__)

LOCALES_DIR = Path(__file__).resolve().parent.parent / "locales"
LANGUAGES = ("fa", "en")
DEFAULT_LANGUAGE = "fa"
FALLBACK_LANGUAGE = "en"


class _SafeDict(dict[str, Any]):
    """Leaves unknown placeholders untouched instead of raising."""

    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


class Translator:
    """Looks up and formats translated strings."""

    def __init__(self, directory: Path = LOCALES_DIR) -> None:
        self.directory = directory
        self.strings: dict[str, dict[str, str]] = {lang: {} for lang in LANGUAGES}
        self.load()

    def load(self) -> None:
        """(Re)load every locale file."""
        for lang in LANGUAGES:
            path = self.directory / f"{lang}.json"
            if path.is_file():
                data = json.loads(path.read_text(encoding="utf-8"))
                self.strings[lang] = {str(key): str(value) for key, value in data.items()}

    def add(self, strings: dict[str, dict[str, str]]) -> None:
        """Merge extra strings, e.g. from a plugin's ``PLUGIN_STRINGS``."""
        for lang, values in strings.items():
            if lang in self.strings and isinstance(values, dict):
                self.strings[lang].update({str(key): str(value) for key, value in values.items()})

    def has(self, key: str, lang: str = FALLBACK_LANGUAGE) -> bool:
        """Whether ``key`` exists in ``lang``."""
        return key in self.strings.get(lang, {})

    def get(self, lang: str, key: str, **values: Any) -> str:
        """Translated, formatted string for ``key``."""
        table = self.strings.get(lang) or {}
        template = table.get(key)
        if template is None:
            template = self.strings[FALLBACK_LANGUAGE].get(key)
        if template is None:
            logger.debug("Missing translation %r", key)
            return key
        if not values:
            return template
        return template.format_map(_SafeDict(values))
