"""Example third-party plugin for RubX Userbot.

Install it from Rubika: send this file to any chat, reply to it with
``.install``, read the review, then send ``.confirm``.
"""

from __future__ import annotations

from userbot.config.permissions import Level
from userbot.core.command import command, on_message
from userbot.core.context import Context, MessageEvent
from userbot.core.plugin_manager import PluginHandle

PLUGIN_NAME = "hello_plugin"
PLUGIN_VERSION = "1.0.0"
PLUGIN_AUTHOR = "Your Name"
PLUGIN_DESCRIPTION = "Greets people and counts messages"
PLUGIN_DEPENDS = ("system",)
PLUGIN_CONFIG = {"greeting": "Hello"}
PLUGIN_STRINGS = {
    "fa": {"hello_plugin.greet": "{greeting}، {name}! ({count} پیام دیده‌ام)"},
    "en": {"hello_plugin.greet": "{greeting}, {name}! (I have seen {count} messages)"},
}

seen = {"count": 0}


async def setup(plugin: PluginHandle) -> None:
    """Runs when the plugin loads."""
    seen["count"] = 0
    plugin.logger.info("hello_plugin ready")


async def teardown(plugin: PluginHandle) -> None:
    """Runs when the plugin unloads."""
    plugin.logger.info("hello_plugin stopped")


@command(
    "hello",
    usage="[name]",
    description="Say hello",
    description_fa="سلام کردن",
    permission=Level.SUDO,
    cooldown=5,
)
async def hello(ctx: Context) -> None:
    """Greets the given name, using the configurable greeting."""
    config = await ctx.app.plugins.handles[PLUGIN_NAME].get_config()
    name = ctx.args.rest() or "world"
    await ctx.respond(ctx.t("hello_plugin.greet", greeting=config["greeting"], name=name, count=seen["count"]))


@on_message(priority=80)
async def counter(event: MessageEvent) -> None:
    """Counts incoming messages (nothing is stored)."""
    seen["count"] += 1
