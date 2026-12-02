"""Shared fixtures: a fake RubX client that validates every call against the real ``rubx.Client``.

The fake refuses any method that ``rubx.Client`` does not define and binds
every call's arguments to the real method signature, so the suite fails when
the userbot calls RubX incorrectly.
"""

from __future__ import annotations

import asyncio
import inspect
import itertools
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

import pytest
from rubx import Client
from rubx.types import Update
from rubx.utils import Markdown

from userbot.config.settings import Settings
from userbot.core.app import Application
from userbot.core.client import UserbotClient
from userbot.core.database import Database

OWNER = "u0owner000000000000000000000000"
OTHER = "u0other000000000000000000000000"
THIRD = "u0third000000000000000000000000"
GROUP = "g0group000000000000000000000000"
CHANNEL = "c0chan0000000000000000000000000"
PRIVATE = OTHER

Responder = Callable[..., Any]


class FakeRubX:
    """Stand-in for ``rubx.Client`` that records validated calls."""

    def __init__(self, guid: str = OWNER) -> None:
        self.guid = guid
        self.auth = "abcdefghijklmnopqrstuvwxyzabcdef"
        self.private_key = "PRIVATEKEYMATERIAL0123456789"
        self.user_agent = Client.USER_AGENT
        self.platform = "PWA"
        self.is_connected = True
        self.markdown = Markdown()
        self.calls: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []
        self.responses: dict[str, Any] = {}
        self.handlers: list[tuple[Any, Any]] = []
        self._ids = itertools.count(1000)
        self.started = False
        self.stopped = False
        self._stop = asyncio.Event()

    def on(self, name: str, response: Any) -> None:
        """Answer calls to ``name`` with ``response`` (an Update, a dict, an exception or a callable)."""
        self.responses[name] = response

    def called(self, name: str) -> list[tuple[tuple[Any, ...], dict[str, Any]]]:
        """Recorded calls of ``name``."""
        return [(args, kwargs) for call, args, kwargs in self.calls if call == name]

    def names(self) -> list[str]:
        """Names of every recorded call in order."""
        return [call for call, _, _ in self.calls]

    def rubino(self) -> FakeRubino:
        inspect.signature(Client.rubino).bind(None)
        return FakeRubino(self)

    def add_handler(self, func: Any, handler: Any) -> None:
        inspect.signature(Client.add_handler).bind(None, func, handler)
        self.handlers.append((func, handler))

    async def start(self, *args: Any, **kwargs: Any) -> FakeRubX:
        inspect.signature(Client.start).bind(None, *args, **kwargs)
        self.started = True
        return self

    async def listen(self) -> None:
        await self._stop.wait()

    async def stop(self) -> None:
        self.stopped = True
        self._stop.set()

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_"):
            raise AttributeError(name)
        real = getattr(Client, name, None)
        if real is None or not callable(real):
            raise AttributeError(f"rubx.Client has no method {name!r}")
        signature = inspect.signature(real)

        async def method(*args: Any, **kwargs: Any) -> Any:
            signature.bind(None, *args, **kwargs)
            self.calls.append((name, args, kwargs))
            response = self.responses.get(name)
            if isinstance(response, BaseException):
                raise response
            if isinstance(response, type) and issubclass(response, BaseException):
                raise response()
            if callable(response) and not isinstance(response, Update):
                response = response(*args, **kwargs)
                if inspect.isawaitable(response):
                    response = await response
            if isinstance(response, BaseException):
                raise response
            if response is None:
                return self._default(name, args, kwargs)
            if isinstance(response, dict):
                return Update(response, self)
            return response

        return method

    def _default(self, name: str, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
        if name in ("send_message", "edit_message") or name.startswith("send_"):
            chat = args[0] if args else kwargs.get("object_guid", "")
            return Update(
                {"status": "OK", "message_update": {"message_id": str(next(self._ids)), "object_guid": chat}}, self
            )
        if name == "user_is_admin":
            return True
        if name in ("download", "download_profile_picture"):
            return b"data"
        return Update({"status": "OK"}, self)


class FakeRubino:
    """Stand-in for ``rubx.rubino.Rubino``; calls are recorded on the parent as ``rubino.<name>``."""

    def __init__(self, parent: FakeRubX) -> None:
        self.parent = parent

    def __getattr__(self, name: str) -> Any:
        from rubx.rubino import Rubino

        if name.startswith("_"):
            raise AttributeError(name)
        real = getattr(Rubino, name, None)
        if real is None or not callable(real):
            raise AttributeError(f"rubx.rubino.Rubino has no method {name!r}")
        signature = inspect.signature(real)
        parent = self.parent

        async def method(*args: Any, **kwargs: Any) -> Any:
            signature.bind(None, *args, **kwargs)
            key = f"rubino.{name}"
            parent.calls.append((key, args, kwargs))
            response = parent.responses.get(key)
            if isinstance(response, BaseException):
                raise response
            if callable(response) and not isinstance(response, Update):
                response = response(*args, **kwargs)
            if isinstance(response, dict):
                return Update(response, parent)
            return response if response is not None else Update({"status": "OK"}, parent)

        return method


def make_update(
    client: Any,
    text: str | None,
    *,
    chat: str = PRIVATE,
    author: str = OWNER,
    message_id: str = "500",
    reply_to: str | None = None,
    action: str = "New",
    extra: dict[str, Any] | None = None,
) -> Update:
    """Build a message update shaped like the documents RubX dispatches."""
    message: dict[str, Any] = {"message_id": message_id, "author_object_guid": author, "type": "Text"}
    if text is not None:
        message["text"] = text
    if reply_to is not None:
        message["reply_to_message_id"] = reply_to
    if extra:
        message.update(extra)
    kind = "Group" if chat.startswith("g0") else "Channel" if chat.startswith("c0") else "User"
    return Update({"message": message, "object_guid": chat, "type": kind, "action": action}, client)


def message_doc(text: str | None, author: str = OTHER, message_id: str = "400", **extra: Any) -> dict[str, Any]:
    """A message document as returned in ``messages`` lists."""
    message: dict[str, Any] = {"message_id": message_id, "author_object_guid": author, "type": "Text"}
    if text is not None:
        message["text"] = text
    message.update(extra)
    return message


class Harness:
    """An application on an in-memory database and a fake RubX client."""

    def __init__(self, app: Application, fake: FakeRubX) -> None:
        self.app = app
        self.fake = fake

    async def send(self, text: str | None, **kwargs: Any) -> Update:
        """Deliver one message update to the dispatcher and wait for it."""
        update = make_update(self.fake, text, **kwargs)
        await self.app.dispatcher.handle_update(update)
        return update

    def texts(self) -> list[str]:
        """Texts the bot sent or edited, in order."""
        out: list[str] = []
        for name, args, kwargs in self.fake.calls:
            if name == "send_message":
                text = args[1] if len(args) > 1 else kwargs.get("text")
                if text is not None:
                    out.append(str(text))
            elif name == "edit_message":
                out.append(str(args[2] if len(args) > 2 else kwargs.get("text")))
        return out

    def last(self) -> str:
        """The newest text the bot produced."""
        texts = self.texts()
        assert texts, "the bot sent nothing"
        return texts[-1]

    def reply_with(self, doc: dict[str, Any]) -> None:
        """Make ``get_messages_by_id`` return ``doc`` as the replied message."""
        self.fake.on("get_messages_by_id", {"messages": [doc]})


def make_settings(tmp_path: Path, **overrides: Any) -> Settings:
    settings = Settings(base_dir=tmp_path, **overrides)
    settings.ensure_dirs()
    return settings


@pytest.fixture
def fake() -> FakeRubX:
    return FakeRubX()


@pytest.fixture
async def harness(tmp_path: Path, fake: FakeRubX) -> AsyncIterator[Harness]:
    settings = make_settings(tmp_path, language="en", external_services=False)
    app = Application(settings, UserbotClient(fake), db=Database(":memory:"))
    results = await app.setup()
    failed = {name: error for name, error in results.items() if error}
    assert not failed, failed
    await app.prefs.set("language", "en")
    app.client.send_limit.limit = 10_000
    yield Harness(app, fake)
    await app.shutdown()


@pytest.fixture
async def bare_app(tmp_path: Path, fake: FakeRubX, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Application]:
    """An application without built-in plugins."""
    settings = make_settings(tmp_path, language="en")
    app = Application(settings, UserbotClient(fake), db=Database(":memory:"))
    monkeypatch.setattr(app.plugins, "discover_builtin", lambda: [])
    await app.setup()
    await app.prefs.set("language", "en")
    yield app
    await app.shutdown()


@pytest.fixture(autouse=True)
def reset_plugin_state() -> None:
    """Module-level rate limiters and trackers of built-in plugins start empty in every test."""
    from userbot.plugins.groups import social
    from userbot.plugins.moderation import engine

    for limiter in (social.filter_limiter, social.greeting_limiter, social.report_limiter):
        limiter.reset()
    engine.reset_state()
