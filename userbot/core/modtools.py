"""Moderation actions shared by the groups and moderation plugins.

Every action goes through RubX (``delete_messages``, ``ban_group_member``,
``unban_group_member``) and is written to the group's moderation log. Group
settings are cached briefly; :func:`save_settings` keeps the cache coherent.
"""

from __future__ import annotations

import logging
import re
import time
from typing import TYPE_CHECKING

from userbot.core.helpers import items
from userbot.database.models import GroupSettings

if TYPE_CHECKING:
    from userbot.core.app import Application

__all__ = [
    "LINK_PATTERN",
    "admin_guids",
    "apply_warning",
    "ban",
    "delete",
    "extract_links",
    "get_settings",
    "is_admin",
    "kick",
    "save_settings",
    "soft_mute",
    "unban",
]

logger = logging.getLogger(__name__)

SETTINGS_TTL = 30.0
ADMINS_TTL = 300.0
ADMIN_PAGES = 20
LINK_PATTERN = re.compile(
    r"(?i)(?:\b(?:https?://|www\.)\S+|\b(?:[a-z0-9-]+\.)+(?:ir|com|net|org|me|io|co|app|xyz|info|link)\b(?:/\S*)?"
    r"|(?<![\w@])@[a-z0-9_]{4,32})"
)
_TRAILING = ".,;:!?)]}»\"'"


def extract_links(text: str) -> list[str]:
    """Links, domains and @usernames found in ``text`` (trailing punctuation removed)."""
    return [match.group(0).rstrip(_TRAILING) for match in LINK_PATTERN.finditer(text or "")]


async def get_settings(app: Application, chat_guid: str) -> GroupSettings:
    """Settings of a group (cached for a short time)."""
    key = f"group:{chat_guid}"
    cached = app.cache.get(key)
    if isinstance(cached, GroupSettings):
        return cached
    settings = await app.repos.groups.settings(chat_guid)
    app.cache.set(key, settings, SETTINGS_TTL)
    return settings


async def save_settings(app: Application, chat_guid: str, settings: GroupSettings) -> None:
    """Persist settings and refresh the cache."""
    await app.repos.groups.save_settings(chat_guid, settings)
    app.cache.set(f"group:{chat_guid}", settings, SETTINGS_TTL)


async def admin_guids(app: Application, chat_guid: str) -> set[str]:
    """Guids of every admin of a group or channel (cached for five minutes)."""
    key = f"admins:{chat_guid}"
    cached = app.cache.get(key)
    if isinstance(cached, set):
        return cached
    api = app.client.raw
    guids: set[str] = set()
    start_id: str | None = None
    for _ in range(ADMIN_PAGES):
        if chat_guid.startswith("g0"):
            result = await app.client.call(api.get_group_admin_members, chat_guid, start_id, idempotent=True)
        else:
            result = await app.client.call(api.get_channel_admin_members, chat_guid, start_id, idempotent=True)
        guids.update(str(member.member_guid) for member in items(result, "in_chat_members") if member.member_guid)
        if not result.has_continue:
            break
        start_id = result.next_start_id
    app.cache.set(key, guids, ADMINS_TTL)
    return guids


async def is_admin(app: Application, chat_guid: str, user_guid: str) -> bool:
    """Whether ``user_guid`` is an admin of the chat."""
    return user_guid in await admin_guids(app, chat_guid)


async def delete(app: Application, chat_guid: str, message_ids: list[str]) -> bool:
    """Delete messages for everyone; returns ``False`` (and logs) when Rubika refuses."""
    if not message_ids:
        return True
    try:
        await app.client.call(app.client.raw.delete_messages, chat_guid, message_ids)
    except Exception as error:
        logger.warning("Could not delete messages in %s: %s", chat_guid, type(error).__name__)
        return False
    return True


async def ban(app: Application, chat_guid: str, user_guid: str, reason: str, actor: str) -> None:
    """Ban a member and log it."""
    await app.client.call(app.client.raw.ban_group_member, chat_guid, user_guid)
    await app.repos.groups.log(chat_guid, "ban", user_guid, reason, actor)


async def unban(app: Application, chat_guid: str, user_guid: str, actor: str) -> None:
    """Lift a ban and log it."""
    await app.client.call(app.client.raw.unban_group_member, chat_guid, user_guid)
    await app.repos.groups.log(chat_guid, "unban", user_guid, "", actor)


async def kick(app: Application, chat_guid: str, user_guid: str, reason: str, actor: str) -> None:
    """Remove a member without a lasting ban: ban, then lift the ban."""
    await app.client.call(app.client.raw.ban_group_member, chat_guid, user_guid)
    await app.client.call(app.client.raw.unban_group_member, chat_guid, user_guid)
    await app.repos.groups.log(chat_guid, "kick", user_guid, reason, actor)


async def soft_mute(
    app: Application, chat_guid: str, user_guid: str, seconds: int | None, reason: str, actor: str
) -> float | None:
    """Mute a member: their new messages are deleted while moderation is on.

    Returns the expiry timestamp, or ``None`` for an indefinite mute.
    """
    expires = time.time() + seconds if seconds else None
    await app.repos.groups.list_add(chat_guid, user_guid, "muted", expires)
    settings = await get_settings(app, chat_guid)
    if not settings.mod_enabled:
        settings.mod_enabled = True
        await save_settings(app, chat_guid, settings)
    await app.repos.groups.log(chat_guid, "mute", user_guid, reason, actor)
    return expires


async def apply_warning(
    app: Application, chat_guid: str, user_guid: str, reason: str, actor: str
) -> tuple[int, int, str | None]:
    """Record a warning and apply the group's warn action at the limit.

    Returns:
        ``(count, limit, action)`` where ``action`` is the action taken at the
        limit (``ban``, ``mute`` or ``kick``) or ``None``.
    """
    settings = await get_settings(app, chat_guid)
    count = await app.repos.groups.add_warning(chat_guid, user_guid, reason, actor)
    await app.repos.groups.log(chat_guid, "warn", user_guid, reason, actor)
    if count < settings.warn_limit:
        return count, settings.warn_limit, None
    action = settings.warn_action
    if action == "ban":
        await ban(app, chat_guid, user_guid, "warn limit", actor)
    elif action == "kick":
        await kick(app, chat_guid, user_guid, "warn limit", actor)
    else:
        await soft_mute(app, chat_guid, user_guid, settings.mute_duration, "warn limit", actor)
    await app.repos.groups.clear_warnings(chat_guid, user_guid)
    return count, settings.warn_limit, action
