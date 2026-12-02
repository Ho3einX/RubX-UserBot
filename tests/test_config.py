"""Settings, preferences and permission levels."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from userbot.config.defaults import validate_pref
from userbot.config.permissions import Level, parse_level
from userbot.config.settings import load_settings, parse_env_file


def test_defaults_without_files(tmp_path: Path) -> None:
    settings = load_settings(tmp_path, environ={})
    assert settings.language == "fa"
    assert settings.prefixes == (".",)
    assert settings.db_path == tmp_path / "storage" / "userbot.db"
    assert settings.session_string is None


def test_precedence_env_over_dotenv_over_json(tmp_path: Path) -> None:
    (tmp_path / "config.json").write_text(json.dumps({"language": "en", "prefixes": ["!"], "log_level": "debug"}))
    (tmp_path / ".env").write_text("RUBX_USERBOT_PREFIXES='/, ,'\nRUBX_USERBOT_SESSION=main\n")
    settings = load_settings(tmp_path, environ={"RUBX_USERBOT_LANG": "fa"})
    assert settings.language == "fa"
    assert settings.prefixes == ("/",)
    assert settings.log_level == "DEBUG"
    assert settings.session_name == "main"


def test_secrets_are_not_in_repr(tmp_path: Path) -> None:
    settings = load_settings(tmp_path, environ={"RUBX_USERBOT_SESSION_STRING": "secret-session-value"})
    assert settings.session_string == "secret-session-value"
    assert "secret-session-value" not in repr(settings)


@pytest.mark.parametrize(
    "env",
    [{"RUBX_USERBOT_LANG": "de"}, {"RUBX_USERBOT_PLATFORM": "ios"}, {"RUBX_USERBOT_SESSION": "../x"}],
)
def test_invalid_settings(tmp_path: Path, env: dict[str, str]) -> None:
    with pytest.raises(ValueError):
        load_settings(tmp_path, environ=env)


def test_env_file_parsing(tmp_path: Path) -> None:
    path = tmp_path / ".env"
    path.write_text("# note\n\nA=1\nB = 'two words'\nbroken\n")
    assert parse_env_file(path) == {"A": "1", "B": "two words"}


def test_pref_validation() -> None:
    assert validate_pref("prefixes", ". !") == [".", "!"]
    assert validate_pref("edit_responses", "off") is False
    assert validate_pref("command_timeout", "30") == 30
    with pytest.raises(ValueError):
        validate_pref("prefixes", "a")
    with pytest.raises(ValueError):
        validate_pref("language", "de")
    with pytest.raises(ValueError):
        validate_pref("command_timeout", "1")
    with pytest.raises(ValueError):
        validate_pref("timezone", "Mars/Base")
    with pytest.raises(KeyError):
        validate_pref("nope", "1")


def test_levels() -> None:
    assert parse_level("owner") is Level.OWNER
    assert parse_level("1") is Level.SUDO
    assert Level.PUBLIC < Level.SUDO < Level.OWNER
    with pytest.raises(ValueError):
        parse_level("admin")
