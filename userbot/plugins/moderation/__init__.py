"""Moderation plugin: the automatic moderation engine and its configuration commands."""

from userbot.plugins.moderation import commands, engine

PLUGIN_NAME = "moderation"
PLUGIN_VERSION = "1.0.0"
PLUGIN_AUTHOR = "Hossein"
PLUGIN_DESCRIPTION = "Automatic moderation for groups the account manages: floods, repeats, links, words, locks"
PLUGIN_DEPENDS = ("system",)

__all__ = ["commands", "engine"]
