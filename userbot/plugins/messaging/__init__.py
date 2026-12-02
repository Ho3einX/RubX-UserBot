"""Messaging plugin: sending, editing, formatting, reading, notes and scheduled messages."""

from __future__ import annotations

from userbot.core.plugin_manager import PluginHandle
from userbot.database.models import Job
from userbot.plugins.messaging import notes, read, send

PLUGIN_NAME = "messaging"
PLUGIN_VERSION = "1.0.0"
PLUGIN_AUTHOR = "Hossein"
PLUGIN_DESCRIPTION = "Send, edit, format, read and search messages; notes and scheduled messages"
PLUGIN_DEPENDS = ("system",)

__all__ = ["notes", "read", "send", "setup", "teardown"]

JOB_KIND = "message"


async def setup(plugin: PluginHandle) -> None:
    """Register the scheduled-message job handler."""
    app = plugin.app

    async def deliver(job: Job) -> None:
        text = str(job.payload.get("text") or "")
        if text:
            await app.client.send_text(job.chat_guid, text)

    app.scheduler.register(JOB_KIND, deliver)


async def teardown(plugin: PluginHandle) -> None:
    """Stop delivering scheduled messages until the plugin loads again."""
    plugin.app.scheduler.unregister(JOB_KIND)
