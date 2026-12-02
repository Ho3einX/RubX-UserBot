"""Groups plugin: group information and settings, member management, locks, filters and reports."""

from userbot.plugins.groups import actions, info, social

PLUGIN_NAME = "groups"
PLUGIN_VERSION = "1.0.0"
PLUGIN_AUTHOR = "Hossein"
PLUGIN_DESCRIPTION = "Group information, member management, locks, keyword filters, greetings and internal reports"
PLUGIN_DEPENDS = ("system",)

__all__ = ["actions", "info", "social"]
