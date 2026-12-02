"""Cache, rate limits, confirmations, tasks, logging redaction, i18n and formatting."""

from __future__ import annotations

import asyncio
import logging

import pytest

from userbot.core.cache import TTLCache
from userbot.core.command import COMMAND_ATTR, CommandRegistry, CommandSpec, RegistryError, command
from userbot.core.confirm import ConfirmationManager
from userbot.core.formatting import Formatter, code_block, human_bytes, human_duration, parse_duration, truncate
from userbot.core.i18n import LANGUAGES, LOCALES_DIR, Translator
from userbot.core.logger import ErrorTracker, RedactingFilter, SecretRegistry
from userbot.core.ratelimit import Cooldowns, SlidingWindow
from userbot.core.tasks import TaskManager


async def test_cache_expiry_and_stats() -> None:
    cache = TTLCache(ttl=0.05, max_size=2)
    cache.set("a", 1)
    cache.set("b", 2)
    cache.set("c", 3)
    assert cache.get("a") is None
    assert cache.get("c") == 3
    await asyncio.sleep(0.06)
    assert cache.get("c") is None
    calls = 0

    async def factory() -> int:
        nonlocal calls
        calls += 1
        return 7

    assert await cache.get_or_set("x", factory) == 7
    assert await cache.get_or_set("x", factory) == 7
    assert calls == 1
    assert cache.invalidate("x") == 1
    assert cache.stats()["hits"] >= 1


def test_sliding_window() -> None:
    now = [0.0]
    window = SlidingWindow(2, 10, clock=lambda: now[0])
    assert window.allow("k") and window.allow("k")
    assert not window.allow("k")
    assert window.retry_after("k") == 10
    now[0] = 10.0
    assert window.allow("k")
    assert window.count("k") == 1


def test_cooldowns() -> None:
    cooldowns = Cooldowns()
    assert cooldowns.remaining("k", 5) == 0
    cooldowns.touch("k")
    assert cooldowns.remaining("k", 5) > 4


async def test_confirmations_are_scoped_and_single_use() -> None:
    manager = ConfirmationManager(timeout=60)

    async def action() -> str:
        return "ok"

    pending = manager.request("chat", "user", "delete", action)
    assert manager.pop("chat", "other") is None
    assert manager.pop("chat", "user", "wrong") is None
    assert manager.pop("chat", "user", pending.token) is pending
    assert manager.pop("chat", "user") is None
    manager.timeout = -1
    manager.request("chat", "user", "x", action)
    assert len(manager) == 0


async def test_task_manager_tracks_failures_and_cancels(caplog: pytest.LogCaptureFixture) -> None:
    tasks = TaskManager(limit=3)

    async def boom() -> None:
        raise ValueError("x")

    async def sleeper() -> None:
        await asyncio.sleep(10)

    tasks.spawn(boom(), "boom")
    record = tasks.spawn(sleeper(), "sleep", owner="plugin:a")
    await asyncio.sleep(0.01)
    assert tasks.failed == 1
    assert [item.name for item in tasks.running()] == ["sleep"]
    assert tasks.cancel_owner("plugin:a") == 1
    await asyncio.sleep(0.01)
    assert record.task.cancelled()
    tasks.spawn(sleeper(), "s1")
    await tasks.shutdown(timeout=1)
    with pytest.raises(RuntimeError):
        tasks.spawn(sleeper(), "late")


def test_secret_redaction() -> None:
    registry = SecretRegistry()
    registry.add("abcdefghijklmnop")
    registry.add("short")
    text = registry.redact('auth=abcdefghijklmnop "password": "hunter2" token: xyz short')
    assert "abcdefghijklmnop" not in text and "hunter2" not in text and "xyz" not in text
    assert "short" in text
    pem = "-----BEGIN RSA PRIVATE KEY-----\nAAAA\n-----END RSA PRIVATE KEY-----"
    assert "AAAA" not in registry.redact(pem)


def test_redacting_filter_and_tracker() -> None:
    registry = SecretRegistry()
    registry.add("supersecretvalue")
    logger = logging.getLogger("userbot.test.redact")
    tracker = ErrorTracker()
    tracker.addFilter(RedactingFilter(registry))
    logger.addHandler(tracker)
    try:
        logger.error("failed with %s", "supersecretvalue")
    finally:
        logger.removeHandler(tracker)
    assert tracker.recent()[0].message == "failed with ***"
    assert tracker.since(60) == 1


def test_locales_have_identical_keys() -> None:
    translator = Translator()
    assert set(translator.strings["fa"]) == set(translator.strings["en"])
    assert set(LANGUAGES) == {path.stem for path in LOCALES_DIR.glob("*.json")}


def test_translator_fallbacks() -> None:
    translator = Translator()
    translator.add({"en": {"x.only_en": "Hello {name}"}})
    assert translator.get("fa", "x.only_en", name="A") == "Hello A"
    assert translator.get("fa", "x.missing") == "x.missing"
    assert translator.get("en", "x.only_en") == "Hello {name}"
    assert translator.get("en", "x.only_en", other=1) == "Hello {name}"


def test_formatting_helpers() -> None:
    assert human_bytes(1536) == "1.5 KB"
    assert human_bytes(None) == "?"
    assert human_duration(3725) == "1h 2m 5s"
    assert human_duration(0) == "0s"
    assert parse_duration("1h30m") == 5400
    assert parse_duration("۹۰") == 90
    for bad in ("", "0", "5x", "10m5"):
        with pytest.raises(ValueError):
            parse_duration(bad)
    assert truncate("abcdef", 4) == "abc…"
    assert "'''" in code_block("```")
    boxed = Formatter("boxed").block("Title", [("a", 1), ("b", None)])
    assert boxed.startswith("╭─ **Title**") and "a: 1" in boxed and "b:" not in boxed
    assert Formatter("unknown").theme == "boxed"


def test_registry_conflicts_and_search() -> None:
    @command("ping", aliases=["p"], description="Latency", description_fa="تاخیر")
    async def ping(ctx: object) -> None:
        return None

    spec: CommandSpec = getattr(ping, COMMAND_ATTR)
    registry = CommandRegistry()
    registry.add(spec)
    assert registry.resolve("P") is spec
    with pytest.raises(RegistryError):
        registry.add(CommandSpec(name="other", func=ping, aliases=("p",)))
    assert registry.search("تاخیر") == [spec]
    assert registry.suggest("pign") == ["ping"]
    assert spec.describe("fa") == "تاخیر"
    registry.remove("ping")
    assert registry.resolve("p") is None


def test_command_decorator_validation() -> None:
    with pytest.raises(ValueError):
        command("bad name")
    with pytest.raises(ValueError):
        command("x", chat_types=["space"])
