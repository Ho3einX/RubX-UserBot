"""Helpers shared by built-in plugins: admin rights, names, files and media."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from userbot.core.context import UserError, chat_type_of
from userbot.core.formatting import human_bytes

if TYPE_CHECKING:
    from rubx.types import Update

    from userbot.core.app import Application
    from userbot.core.context import Context

__all__ = [
    "ALL_RIGHTS",
    "account_rights",
    "display_name",
    "download_media",
    "ensure_right",
    "file_info",
    "items",
    "resolve_chat",
    "resolve_local_file",
    "short_guid",
    "unique_path",
    "write_file",
]

ALL_RIGHTS = "*"
RIGHTS_TTL = 60.0
ADMIN_PAGES = 20


def short_guid(guid: str | None) -> str:
    """Abbreviated guid for display."""
    if not guid:
        return "-"
    return guid if len(guid) <= 12 else f"{guid[:6]}…{guid[-4:]}"


def items(result: Any, key: str) -> list[Any]:
    """The list stored under ``key`` in a RubX result, or an empty list."""
    if result is None:
        return []
    value = result.find_keys(key)
    return value if isinstance(value, list) else []


async def _admin_entry(app: Application, chat_guid: str, user_guid: str) -> Any:
    """The admin member entry of ``user_guid`` in a group or channel, or ``None``."""
    api = app.client.raw
    start_id: str | None = None
    for _ in range(ADMIN_PAGES):
        if chat_guid.startswith("g0"):
            result = await app.client.call(api.get_group_admin_members, chat_guid, start_id, idempotent=True)
        else:
            result = await app.client.call(api.get_channel_admin_members, chat_guid, start_id, idempotent=True)
        for member in items(result, "in_chat_members"):
            if member.member_guid == user_guid:
                return member
        if not result.has_continue:
            return None
        start_id = result.next_start_id
    return None


async def account_rights(app: Application, chat_guid: str) -> set[str] | None:
    """Admin rights of the logged-in account in a group or channel.

    Returns ``None`` when the account is not an admin, ``{"*"}`` for the
    creator, else the access list Rubika reports. Cached for a minute.
    """
    me = app.client.guid
    if not me or chat_type_of(chat_guid) == "private":
        return None
    key = f"rights:{chat_guid}"
    cached = app.cache.get(key, "missing")
    if cached != "missing":
        return cast("set[str] | None", cached)
    entry = await _admin_entry(app, chat_guid, me)
    rights: set[str] | None
    if entry is None:
        rights = None
    elif str(entry.join_type or "") == "Creator":
        rights = {ALL_RIGHTS}
    else:
        api = app.client.raw
        if chat_guid.startswith("g0"):
            result = await app.client.call(api.get_group_admin_access_list, chat_guid, me, idempotent=True)
        else:
            result = await app.client.call(api.get_channel_admin_access_list, chat_guid, me, idempotent=True)
        access = result.find_keys("access_list") if result is not None else None
        rights = {str(item) for item in access} if isinstance(access, list) else set()
    app.cache.set(key, rights, RIGHTS_TTL)
    return rights


async def ensure_right(ctx: Context, right: str | None = None) -> None:
    """Raise a :class:`UserError` unless the account is an admin (with ``right``) of the current chat."""
    rights = await account_rights(ctx.app, ctx.chat_guid)
    if rights is None:
        raise UserError("error.not_admin")
    if right is not None and ALL_RIGHTS not in rights and right not in rights:
        raise UserError("error.no_permission", right=right)


async def display_name(app: Application, guid: str) -> str:
    """A readable name for a user, group or channel (cached); falls back to the short guid."""
    key = f"name:{guid}"
    cached = app.cache.get(key)
    if isinstance(cached, str):
        return cached
    name = short_guid(guid)
    try:
        info = await app.client.call(app.client.raw.get_info, guid, idempotent=True)
    except Exception:
        info = None
    if info is not None:
        title = info.find_keys("title")
        first = info.find_keys("first_name")
        last = info.find_keys("last_name")
        if isinstance(title, str) and title:
            name = title
        elif isinstance(first, str) and first:
            name = f"{first} {last}".strip() if isinstance(last, str) else first
    app.cache.set(key, name, 600)
    return name


def file_info(message: Update) -> dict[str, Any] | None:
    """Fields of the ``file_inline`` of a message, or ``None`` when it has no file."""
    inline = message.file_inline
    if inline is None:
        return None
    data = inline.as_dict() if hasattr(inline, "as_dict") else dict(inline)
    return {
        "type": data.get("type"),
        "file_name": data.get("file_name"),
        "mime": data.get("mime"),
        "size": data.get("size"),
        "size_text": human_bytes(data.get("size")),
        "width": data.get("width"),
        "height": data.get("height"),
        "duration": data.get("time"),
        "file_id": data.get("file_id"),
        "dc_id": data.get("dc_id"),
        "has_thumbnail": bool(data.get("thumb_inline")),
    }


def resolve_local_file(app: Application, name: str) -> Path:
    """A path inside the downloads directory; rejects anything outside it.

    Raises:
        UserError: Path escapes the directory or the file does not exist.
    """
    base = app.settings.downloads_dir.resolve()
    candidate = (base / name).resolve()
    if candidate != base and base not in candidate.parents:
        raise UserError("error.file_not_allowed")
    if not candidate.is_file():
        raise UserError("error.file_not_found", name=name)
    limit = int(app.prefs.get("max_upload_mb")) * 1024 * 1024
    if candidate.stat().st_size > limit:
        raise UserError("error.file_too_large", limit=human_bytes(limit))
    return candidate


def unique_path(directory: Path, name: str) -> Path:
    """A non-existing path in ``directory`` for a sanitised ``name``."""
    safe = "".join(char if char.isalnum() or char in "._- " else "_" for char in Path(name).name).strip() or "file"
    path = directory / safe
    if not path.exists():
        return path
    stem, suffix = path.stem, path.suffix
    return directory / f"{stem}-{int(time.time() * 1000)}{suffix}"


async def download_media(ctx: Context, message: Update, progress: bool = True) -> tuple[bytes, dict[str, Any]]:
    """Download the file of ``message`` after a size check, reporting progress on long transfers.

    Raises:
        UserError: No media, or the file is larger than ``max_upload_mb``.
    """
    info = file_info(message)
    if info is None:
        raise UserError("error.no_media")
    limit = int(ctx.app.prefs.get("max_upload_mb")) * 1024 * 1024
    size = int(info.get("size") or 0)
    if size > limit:
        raise UserError("error.file_too_large", limit=human_bytes(limit))
    state = {"last": 0.0}

    async def report(total: int, done: int) -> None:
        now = time.monotonic()
        if not progress or now - state["last"] < 3 or not total:
            return
        state["last"] = now
        await ctx.respond(ctx.t("media.progress", percent=int(done * 100 / total), size=human_bytes(total)))

    data = await ctx.client.call(ctx.api.download, message.file_inline, callback=report)
    return bytes(data), info


async def write_file(path: Path, data: bytes) -> None:
    """Write bytes without blocking the event loop."""
    await asyncio.to_thread(path.write_bytes, data)


async def resolve_chat(ctx: Context, value: str) -> str:
    """Chat guid from ``me``, a guid or a ``@username``."""
    text = value.strip()
    if text in ("me", "saved", "cloud"):
        guid = ctx.app.client.guid
        if not guid:
            raise UserError("error.not_found")
        return guid
    if text[:2] in ("u0", "g0", "c0", "b0", "s0") and len(text) > 10:
        return text
    result = await ctx.client.call(ctx.api.get_object_by_username, text.lstrip("@"), idempotent=True)
    guid = result.find_keys(("object_guid", "user_guid", "group_guid", "channel_guid")) if result else None
    if not isinstance(guid, str) or not guid:
        raise UserError("error.user_not_found", user=text)
    return guid
