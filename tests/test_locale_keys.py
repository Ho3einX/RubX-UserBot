"""Every literal translation key used in the code exists in both locales."""

from __future__ import annotations

import re
from pathlib import Path

from userbot.core.i18n import Translator

ROOT = Path(__file__).resolve().parent.parent / "userbot"
PATTERNS = (
    re.compile(r"""\bt\(\s*["']([a-z_]+\.[a-z0-9_.]+)["']"""),
    re.compile(r"""UserError\(\s*["']([a-z_]+\.[a-z0-9_.]+)["']"""),
    re.compile(r"""i18n\.get\([^,]+,\s*["']([a-z_]+\.[a-z0-9_.]+)["']"""),
    re.compile(r"""\bkey\s*=\s*["']([a-z_]+\.[a-z0-9_.]+)["']"""),
)


def used_keys() -> set[str]:
    keys: set[str] = set()
    for path in ROOT.rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        for pattern in PATTERNS:
            keys.update(pattern.findall(source))
    return keys


def test_all_used_keys_are_translated() -> None:
    translator = Translator()
    keys = used_keys()
    assert len(keys) > 50
    missing = sorted(key for key in keys if key not in translator.strings["en"] or key not in translator.strings["fa"])
    assert not missing, missing


def test_placeholders_match_between_languages() -> None:
    translator = Translator()
    field = re.compile(r"{(\w+)}")
    for key, english in translator.strings["en"].items():
        persian = translator.strings["fa"][key]
        assert set(field.findall(english)) == set(field.findall(persian)), key
