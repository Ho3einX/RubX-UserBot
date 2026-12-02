"""System plugin: help, plugins, configuration, diagnostics, backups and lifecycle."""

from userbot.plugins.system import data, info, manage
from userbot.plugins.system.manage import setup

PLUGIN_NAME = "system"
PLUGIN_VERSION = "1.0.0"
PLUGIN_AUTHOR = "Hossein"
PLUGIN_DESCRIPTION = "Help, plugin management, configuration, diagnostics, backups and lifecycle"

__all__ = ["data", "info", "manage", "setup"]
