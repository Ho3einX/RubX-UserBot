"""Argument parsing and command splitting."""

from __future__ import annotations

import pytest

from userbot.core.args import UsageError, parse_args, split_command


def test_split_command_prefixes() -> None:
    assert split_command(".ping", ["."]) == (".", "ping", "")
    assert split_command("!!help me", ["!", "!!"]) == ("!!", "help", "me")
    assert split_command(".Help", ["."]) == (".", "help", "")
    assert split_command(".راهنما x", ["."]) == (".", "راهنما", "x")
    assert split_command(".say\nline two", ["."]) == (".", "say", "line two")


@pytest.mark.parametrize("text", ["...", ".5", ". ping", "ping", ".", ".a-b", ""])
def test_not_commands(text: str) -> None:
    assert split_command(text, ["."]) is None


def test_parse_quotes_and_flags() -> None:
    parsed = parse_args('"hello world" «سلام دنیا» --force --mode=fast -5')
    assert parsed.args == ["hello world", "سلام دنیا", "-5"]
    assert parsed.flags == {"force": True, "mode": "fast"}
    assert parsed.flag("force")
    assert parsed.rest(1) == "سلام دنیا -5"


def test_unbalanced_quotes_fall_back() -> None:
    assert parse_args('a "b c').args == ["a", '"b', "c"]


def test_int_and_text_after() -> None:
    parsed = parse_args("۱۲ **bold** text")
    assert parsed.int(0) == 12
    assert parsed.text_after(1) == "**bold** text"
    with pytest.raises(UsageError):
        parsed.int(1)
    with pytest.raises(UsageError):
        parsed.int(0, maximum=5)
    assert parse_args("").int(0, default=3) == 3
    with pytest.raises(UsageError):
        parse_args("").int(0)
