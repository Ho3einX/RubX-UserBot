"""Utilities plugin and its helpers (calculator, Jalali calendar, time parsing)."""

from __future__ import annotations

import asyncio
import hashlib
import json
from datetime import date

import pytest

from tests.conftest import GROUP, Harness, message_doc
from userbot.core.jalali import gregorian_to_jalali
from userbot.core.safe_calc import CalcError, evaluate
from userbot.core.timeparse import TimeParseError, parse_when


@pytest.mark.parametrize(
    ("expr", "value"),
    [("2+3*4", 14), ("2^10", 1024), ("(1+2)*3", 9), ("10//3", 3), ("-5+2", -3), ("۲×۳", 6), ("sqrt(16)", 4.0)],
)
def test_calc_values(expr: str, value: float) -> None:
    assert evaluate(expr) == value


@pytest.mark.parametrize(
    "expr",
    ["__import__('os')", "open('x')", "2**100000", "9**9**9", "a+1", "1/0", "factorial(100000)", "", "x" * 300, "[1]"],
)
def test_calc_rejects(expr: str) -> None:
    with pytest.raises(CalcError):
        evaluate(expr)


def test_jalali_known_dates() -> None:
    assert gregorian_to_jalali(date(2024, 3, 20)) == (1403, 1, 1)
    assert gregorian_to_jalali(date(2025, 3, 21)) == (1404, 1, 1)
    assert gregorian_to_jalali(date(2026, 12, 2)) == (1405, 9, 11)
    assert gregorian_to_jalali(date(2000, 1, 1)) == (1378, 10, 11)


def test_parse_when() -> None:
    now = 1_700_000_000.0
    assert parse_when("10m", "UTC", now) == now + 600
    assert 0 < parse_when("23:59", "UTC", now) - now <= 86400
    assert parse_when("2030-01-01 10:00", "UTC", now) > now
    for bad in ("2020-01-01 10:00", "tomorrow", "2030-02-30 10:00"):
        with pytest.raises(TimeParseError):
            parse_when(bad, "UTC", now)


async def test_time_date_calc_random_choose(harness: Harness) -> None:
    await harness.send(".time UTC")
    assert "(UTC)" in harness.last()
    await harness.send(".time Mars/Base", message_id="501")
    assert "Invalid" in harness.last()
    await harness.send(".date", message_id="502")
    assert "Solar Hijri" in harness.last()
    await harness.send(".calc (2+3)*4", message_id="503")
    assert "**20**" in harness.last()
    await harness.send(".calc __import__('os')", message_id="504")
    assert "Invalid" in harness.last()
    await harness.send(".random 5 5", message_id="505")
    assert "🎲 5" in harness.last()
    await harness.send(".choose tea | coffee", message_id="506")
    assert harness.last() in ("👉 tea", "👉 coffee")
    await harness.send(".choose alone", message_id="507")
    assert "two options" in harness.last()


async def test_encoders_and_generators(harness: Harness) -> None:
    await harness.send(".base64 encode سلام")
    encoded = harness.last().split("\n")[1]
    await harness.send(f".base64 decode {encoded}", message_id="501")
    assert "سلام" in harness.last()
    await harness.send(".base64 decode !!!", message_id="502")
    assert "Invalid" in harness.last()
    await harness.send(".urlencode a b&c", message_id="503")
    assert "a%20b%26c" in harness.last()
    await harness.send(".urldecode a%20b", message_id="504")
    assert "a b" in harness.last()
    await harness.send(".hash sha256 abc", message_id="505")
    assert hashlib.sha256(b"abc").hexdigest() in harness.last()
    await harness.send(".hash crc abc", message_id="506")
    assert "Invalid" in harness.last()
    harness.reply_with(message_doc('{"a": [1, 2]}'))
    await harness.send(".json", reply_to="400", message_id="507")
    assert json.loads(harness.last().strip("`\n")) == {"a": [1, 2]}
    await harness.send(".json {bad", message_id="508")
    assert "Invalid JSON" in harness.last()
    await harness.send(".password 20", message_id="509")
    password = harness.last().split("`")[1]
    assert len(password) == 20 and any(c.isdigit() for c in password) and any(c.isupper() for c in password)
    await harness.send(".uuid", message_id="510")
    assert len(harness.last().strip("`")) == 36


async def test_qr(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("qrcode")
    await harness.send(".qr https://rubika.ir")
    assert harness.fake.called("send_photo")[0][0][1][:4] == b"\x89PNG"
    import userbot.plugins.utilities as utilities

    monkeypatch.setattr(utilities, "has_qrcode", lambda: False)
    await harness.send(".qr x", message_id="501")
    assert "qrcode" in harness.last()


async def test_timer_and_stopwatch(harness: Harness) -> None:
    await harness.send(".timer 1s tea")
    assert "Timer set" in harness.last()
    await asyncio.sleep(1.2)
    assert harness.last() == "⏰ Timer finished: tea"
    await harness.send(".timer 2d", message_id="501")
    assert "Invalid" in harness.last()
    await harness.send(".stopwatch", message_id="502")
    assert "No stopwatch" in harness.last()
    await harness.send(".sw start", message_id="503")
    await harness.send(".sw", message_id="504")
    assert "Elapsed" in harness.last()
    await harness.send(".sw stop", message_id="505")
    assert "Time:" in harness.last()


async def test_timer_can_be_cancelled(harness: Harness) -> None:
    await harness.send(".timer 1h long")
    record = harness.app.tasks.running(owner="plugin:utilities")[0]
    await harness.send(f".cancel {record.id}", message_id="501")
    assert "Cancelled" in harness.last()


async def test_poll(harness: Harness) -> None:
    await harness.send('.poll "Lunch?" Pizza Kebab --public', chat=GROUP)
    args, kwargs = harness.fake.called("create_poll")[0]
    assert args == (GROUP, "Lunch?", ["Pizza", "Kebab"]) and kwargs["is_anonymous"] is False
    await harness.send('.poll "2+2?" 3 4 --quiz=2', chat=GROUP, message_id="501")
    assert harness.fake.called("create_poll")[1][1]["correct_option_index"] == 1
    await harness.send('.poll "Q" only', chat=GROUP, message_id="502")
    assert "Usage" in harness.last()
    await harness.send('.poll "Q" a b --quiz=5', chat=GROUP, message_id="503")
    assert "options" in harness.last()


async def test_external_lookups(harness: Harness) -> None:
    await harness.send(".weather Tehran")
    assert "disabled" in harness.last()
    harness.app.http.enabled = True
    answers = {
        "wttr": {
            "current_condition": [
                {
                    "temp_C": "12",
                    "FeelsLikeC": "10",
                    "humidity": "40",
                    "windspeedKmph": "5",
                    "weatherDesc": [{"value": "Sunny"}],
                }
            ]
        },
        "ipinfo": {"ip": "8.8.8.8", "city": "Mountain View", "org": "Google"},
    }

    async def fake_json(url: str, params: object = None) -> object:
        return answers["wttr"] if "wttr" in url else answers["ipinfo"]

    harness.app.http.get_json = fake_json
    harness.app.dispatcher.cooldowns = type(harness.app.dispatcher.cooldowns)()
    await harness.send(".weather Tehran", message_id="501")
    assert "12°C" in harness.last() and "Sunny" in harness.last()
    await harness.send(".ipinfo 8.8.8.8", message_id="502")
    assert "Mountain View" in harness.last()
    await harness.send(".ipinfo 192.168.1.1", message_id="503")
    assert "public IP" in harness.last()
    await harness.send(".ua", message_id="504")
    assert "PWA" in harness.last()
