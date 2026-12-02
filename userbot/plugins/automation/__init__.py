"""Automation plugin: auto replies, auto save, auto forward, auto formatting, tasks and reminders.

Nothing here runs until the owner enables it: the ``automation_enabled``
preference is off by default, every rule is scoped to one chat (or to private
chats), and all automatic sending is rate limited globally and per chat.
"""

from __future__ import annotations

from userbot.core.plugin_manager import PluginHandle
from userbot.database.models import Job
from userbot.plugins.automation import engine, rules, tasks

PLUGIN_NAME = "automation"
PLUGIN_VERSION = "1.0.0"
PLUGIN_AUTHOR = "Hossein"
PLUGIN_DESCRIPTION = "Auto replies, auto save, auto forward, auto formatting, recurring tasks and reminders"
PLUGIN_DEPENDS = ("system",)
PLUGIN_CONFIG = {"autoformat": False}

__all__ = ["engine", "rules", "setup", "tasks", "teardown"]


async def setup(plugin: PluginHandle) -> None:
    """Register the reminder and task job handlers."""
    app = plugin.app

    async def remind(job: Job) -> None:
        text = str(job.payload.get("text") or "")
        lang = str(app.prefs.get("language"))
        await app.client.send_text(job.chat_guid, app.i18n.get(lang, "remind.delivery", text=text))

    async def run_task(job: Job) -> None:
        if not app.prefs.get("automation_enabled"):
            return
        if not engine.limits.allow(app, job.chat_guid):
            return
        await app.client.send_text(job.chat_guid, str(job.payload.get("text") or ""))

    app.scheduler.register(tasks.REMINDER, remind)
    app.scheduler.register(tasks.AUTOTASK, run_task)
    engine.limits.reset()


async def teardown(plugin: PluginHandle) -> None:
    """Stop handling reminders and tasks."""
    plugin.app.scheduler.unregister(tasks.REMINDER)
    plugin.app.scheduler.unregister(tasks.AUTOTASK)
