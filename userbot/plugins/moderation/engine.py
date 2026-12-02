"""The automatic moderation engine.

Runs first (priority 10) on every group message from someone else, only in
groups where the owner enabled moderation. Admins and whitelisted members are
never touched. A violation deletes the message, applies the configured
follow-up (warn, soft mute or ban) and stops later handlers from seeing it.
"""

from __future__ import annotations

import hashlib
import logging
import time
from collections import defaultdict, deque
from typing import Any

from userbot.core.command import on_message
from userbot.core.context import MessageEvent, StopPropagation
from userbot.core.modtools import apply_warning, ban, delete, extract_links, get_settings, is_admin, soft_mute
from userbot.database.models import GroupSettings

logger = logging.getLogger(__name__)

ACTOR = "automod"
REPEAT_WINDOW = 60.0
MEDIA_LOCKS = {"Image": "photo", "Video": "video", "Gif": "gif", "Voice": "voice", "Music": "music", "File": "file"}
TRACK_LIMIT = 5000

_flood: defaultdict[tuple[str, str], deque[float]] = defaultdict(deque)
_repeats: defaultdict[tuple[str, str], deque[tuple[str, float]]] = defaultdict(deque)


def reset_state() -> None:
    """Forget flood and repeat history (used by tests and on reload)."""
    _flood.clear()
    _repeats.clear()


def content_kind(message: Any) -> str | None:
    """Lock category of a message: a media kind, ``sticker``, ``poll`` or ``text``."""
    if message.sticker:
        return "sticker"
    if message.poll:
        return "poll"
    inline = message.file_inline
    if inline is not None:
        return MEDIA_LOCKS.get(str(inline.type))
    if message.is_text:
        return "text"
    return None


def is_flooding(key: tuple[str, str], settings: GroupSettings, now: float) -> bool:
    """Record a message and report whether the member exceeded the flood limit."""
    if len(_flood) > TRACK_LIMIT:
        _flood.clear()
    events = _flood[key]
    while events and now - events[0] > settings.flood_window:
        events.popleft()
    events.append(now)
    if len(events) > settings.flood_limit:
        events.clear()
        return True
    return False


def is_repeating(key: tuple[str, str], text: str, settings: GroupSettings, now: float) -> bool:
    """Record a text and report whether it was repeated ``repeat_limit`` times within a minute."""
    if not text:
        return False
    if len(_repeats) > TRACK_LIMIT:
        _repeats.clear()
    digest = hashlib.sha1(text.strip().lower().encode("utf-8")).hexdigest()
    history = _repeats[key]
    while history and now - history[0][1] > REPEAT_WINDOW:
        history.popleft()
    history.append((digest, now))
    if sum(1 for item, _ in history if item == digest) >= settings.repeat_limit:
        history.clear()
        return True
    return False


def link_violation(links: list[str], rules: list[tuple[str, str]], antilink: bool) -> str | None:
    """The first link that breaks the rules: allowed patterns win, blocked patterns always apply."""
    for link in links:
        lowered = link.lower()
        if any(pattern in lowered for pattern, action in rules if action == "allow"):
            continue
        if any(pattern in lowered for pattern, action in rules if action == "block"):
            return link
        if antilink:
            return link
    return None


async def detect(event: MessageEvent, settings: GroupSettings) -> tuple[str, str] | None:
    """The violation of a message as ``(kind, detail)``, or ``None``."""
    app = event.app
    chat, author = event.chat_guid, event.author_guid
    repo = app.repos.groups
    message = event.message
    text = event.text
    if await repo.in_list(chat, author, "blacklist"):
        return "blacklist", ""
    if await repo.in_list(chat, author, "muted"):
        return "muted", ""
    if settings.antibot and author.startswith("b0"):
        return "bot", ""
    kind = content_kind(message)
    if kind is not None and kind in settings.locks:
        return "lock", kind
    if message.is_forward and (settings.antiforward or "forward" in settings.locks):
        return "forward", ""
    links = extract_links(text)
    if links:
        rules = await repo.link_rules(chat)
        bad = link_violation(links, rules, settings.antilink or "links" in settings.locks)
        if bad is not None:
            return "link", bad[:60]
    if settings.word_filter and text:
        lowered = text.lower()
        for word in await app.cache.get_or_set(f"words:{chat}", lambda: repo.words(chat), ttl=30):
            if word in lowered:
                return "word", word
    now = time.monotonic()
    if settings.antiflood and is_flooding((chat, author), settings, now):
        return "flood", ""
    if settings.antispam and is_repeating((chat, author), text, settings, now):
        return "repeat", ""
    return None


async def enforce(event: MessageEvent, settings: GroupSettings, kind: str, detail: str) -> None:
    """Delete the message and apply the follow-up for ``kind``."""
    app = event.app
    chat, author = event.chat_guid, event.author_guid
    deleted = await delete(app, chat, [event.message_id])
    reason = f"{kind}:{detail}" if detail else kind
    try:
        if kind == "blacklist":
            await ban(app, chat, author, "blacklist", ACTOR)
        elif kind == "flood" and settings.flood_action == "mute":
            await soft_mute(app, chat, author, settings.mute_duration, "flood", ACTOR)
        elif kind == "flood" and settings.flood_action == "warn":
            await apply_warning(app, chat, author, "flood", ACTOR)
        elif deleted and kind != "muted":
            await app.repos.groups.log(chat, "delete", author, reason, ACTOR)
    except Exception as error:
        logger.warning("Moderation follow-up %s failed in %s: %s", kind, chat, type(error).__name__)


@on_message(name="automod", priority=10, chat_types=["group"])
async def automod(event: MessageEvent) -> None:
    """Check one group message against the group's moderation settings."""
    if event.message.is_event:
        return
    settings = await get_settings(event.app, event.chat_guid)
    if not settings.mod_enabled:
        return
    author = event.author_guid
    if not author or author == event.chat_guid or author == event.app.client.guid:
        return
    repo = event.app.repos.groups
    if await repo.in_list(event.chat_guid, author, "whitelist"):
        return
    if await is_admin(event.app, event.chat_guid, author):
        return
    violation = await detect(event, settings)
    if violation is None:
        return
    await enforce(event, settings, *violation)
    raise StopPropagation
