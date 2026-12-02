"""The automation engine: matches incoming messages against rules, within strict limits."""

from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING

from userbot.core.command import on_message
from userbot.core.context import MessageEvent
from userbot.core.helpers import display_name
from userbot.core.ratelimit import Cooldowns, SlidingWindow
from userbot.database.models import Rule

if TYPE_CHECKING:
    from userbot.core.app import Application

logger = logging.getLogger(__name__)

RULE_KINDS = ("reply", "autosave", "autoforward")
HOUR = 3600.0
MARKDOWN_HINT = re.compile(r"(\*\*.+?\*\*|__.+?__|\|\|.+?\|\||~~.+?~~|`[^`]+`|\[.+?\]\(.+?\))")


class Limits:
    """Global and per-chat hourly caps for everything automation sends."""

    def __init__(self) -> None:
        self.cooldowns = Cooldowns()
        self._global = SlidingWindow(limit=30, window=HOUR)
        self._chat = SlidingWindow(limit=5, window=HOUR)

    def reset(self) -> None:
        """Forget every counter."""
        self.cooldowns = Cooldowns()
        self._global.reset()
        self._chat.reset()

    def allow(self, app: Application, chat_guid: str) -> bool:
        """Count one automatic message if both hourly caps permit it."""
        self._global.limit = int(app.prefs.get("automation_hourly_limit"))
        self._chat.limit = int(app.prefs.get("automation_chat_limit"))
        if self._global.retry_after() > 0 or self._chat.retry_after(chat_guid) > 0:
            return False
        self._global.allow()
        self._chat.allow(chat_guid)
        return True

    def cooled(self, rule: Rule, chat_guid: str) -> bool:
        """Whether a rule may fire again in a chat; marks it as fired when so."""
        key = f"{rule.id}:{chat_guid}"
        if self.cooldowns.remaining(key, rule.cooldown) > 0:
            return False
        self.cooldowns.touch(key)
        return True


limits = Limits()


def scope_matches(rule: Rule, chat_guid: str, chat_type: str) -> bool:
    """Whether a rule applies to a chat."""
    if rule.scope == "chat":
        return rule.chat_guid == chat_guid
    if rule.scope == "private":
        return chat_type == "private"
    return False


def text_matches(rule: Rule, text: str, has_media: bool) -> bool:
    """Whether the message satisfies the rule's trigger."""
    trigger = rule.trigger
    if rule.match_type == "any":
        return True
    if rule.match_type == "media":
        return has_media
    if not text:
        return False
    if rule.match_type == "exact":
        return text.strip().lower() == trigger.lower()
    if rule.match_type == "regex":
        try:
            return re.search(trigger, text[:2000], re.IGNORECASE) is not None
        except re.error:
            return False
    return trigger.lower() in text.lower()


async def enabled_rules(app: Application) -> list[Rule]:
    """Enabled automation rules (cached briefly)."""
    rules = await app.cache.get_or_set("automation:rules", app.repos.rules.enabled, ttl=30)
    return [rule for rule in rules if rule.kind in RULE_KINDS]


def invalidate(app: Application) -> None:
    """Drop the cached rule list after a change."""
    app.cache.invalidate("automation:rules")


async def _apply(event: MessageEvent, rule: Rule) -> None:
    app = event.app
    chat = event.chat_guid
    if rule.kind == "reply":
        name = await display_name(app, event.author_guid)
        text = rule.response.replace("{name}", name)
        await event.client.send_text(chat, text, reply_to=event.message_id)
    elif rule.kind == "autosave":
        me = app.client.guid
        if me:
            await app.client.call(app.client.raw.forward_messages, chat, me, [event.message_id])
    elif rule.kind == "autoforward" and rule.target_guid:
        await app.client.call(app.client.raw.forward_messages, chat, rule.target_guid, [event.message_id])
    await app.repos.rules.hit(rule.id)


@on_message(name="automation", priority=70, chat_types=["private", "group", "channel"])
async def automation_handler(event: MessageEvent) -> None:
    """Run matching rules for one incoming message."""
    app = event.app
    if not app.prefs.get("automation_enabled") or event.message.is_event:
        return
    author = event.author_guid
    if author.startswith("b0") or author == app.client.guid:
        return
    rules = await enabled_rules(app)
    if not rules:
        return
    has_media = event.message.file_inline is not None
    replied = False
    for rule in rules:
        if not scope_matches(rule, event.chat_guid, event.chat_type):
            continue
        if rule.kind == "reply" and (replied or event.chat_type == "channel"):
            continue
        if not text_matches(rule, event.text, has_media) or not limits.cooled(rule, event.chat_guid):
            continue
        if not limits.allow(app, event.chat_guid):
            logger.info("Automation limit reached; rule %d skipped", rule.id)
            return
        try:
            await _apply(event, rule)
        except Exception as error:
            logger.warning("Automation rule %d failed: %s", rule.id, type(error).__name__)
        replied = replied or rule.kind == "reply"


@on_message(name="autoformat", priority=90, include_own=True)
async def autoformat_handler(event: MessageEvent) -> None:
    """Re-send the owner's own plain messages that contain Markdown as formatted text (when enabled)."""
    if not event.is_own or not event.text or event.message.is_edited:
        return
    handle = event.app.plugins.handles.get("automation")
    if handle is None or not (await handle.get_config()).get("autoformat"):
        return
    if not MARKDOWN_HINT.search(event.text):
        return
    if any(event.text.lstrip().startswith(prefix) for prefix in event.app.prefixes):
        return
    await event.client.edit_text(event.chat_guid, event.message_id, event.text)
