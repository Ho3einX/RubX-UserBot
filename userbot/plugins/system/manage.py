"""Plugin management, configuration, permissions, confirmations and lifecycle commands."""

from __future__ import annotations

import asyncio
import logging
import time

from userbot.config.defaults import PREFERENCES
from userbot.config.permissions import Level, parse_level
from userbot.core.command import command
from userbot.core.context import Context, UserError
from userbot.core.helpers import download_media, short_guid
from userbot.core.logger import set_level
from userbot.core.plugin_manager import PluginError, PluginHandle

logger = logging.getLogger(__name__)

CATEGORY = "system"
PROTECTED_COMMANDS = frozenset({"help", "enable", "disable", "confirm", "abort", "reload", "config"})


@command(
    "plugins",
    description="List plugins and their state",
    description_fa="فهرست افزونه‌ها و وضعیت آن‌ها",
    category=CATEGORY,
)
async def plugins_command(ctx: Context) -> None:
    """Every known plugin with an icon for its state."""
    manager = ctx.app.plugins
    names = sorted(set(manager.discover_builtin()) | set(manager.discover_external()) | set(manager.plugins))
    lines = []
    for name in names:
        info = manager.plugins.get(name)
        if info is not None and info.loaded:
            icon, detail = "✅", f"v{info.version}, {len(info.commands)} cmd"
        elif info is not None and info.error:
            icon, detail = "❌", info.error[:60]
        elif info is not None and not info.enabled:
            icon, detail = "⏸", ctx.t("plugins.disabled")
        else:
            icon, detail = "⚪", ctx.t("plugins.not_loaded")
        builtin = "" if info is None or info.builtin else " 🧩"
        lines.append(f"{icon} **{name}**{builtin} — {detail}")
    await ctx.respond(ctx.fmt.section(ctx.t("plugins.title", count=len(names)), lines))


@command(
    "plugininfo",
    aliases=["pinfo"],
    usage="<plugin>",
    description="Details of one plugin",
    description_fa="جزئیات یک افزونه",
    category=CATEGORY,
    min_args=1,
)
async def plugininfo_command(ctx: Context) -> None:
    """Metadata, commands and handlers of a plugin."""
    name = (ctx.args.get(0) or "").lower()
    info = ctx.app.plugins.plugins.get(name)
    if info is None:
        raise UserError("plugins.unknown", name=name)
    pairs = [
        (ctx.t("plugins.version"), info.version),
        (ctx.t("plugins.author"), info.author or "-"),
        (ctx.t("plugins.description"), info.description or "-"),
        (ctx.t("plugins.source"), ctx.t("plugins.builtin") if info.builtin else ctx.t("plugins.external")),
        (ctx.t("plugins.depends"), ", ".join(info.depends) or "-"),
        (ctx.t("plugins.state"), ctx.t("plugins.loaded") if info.loaded else ctx.t("plugins.not_loaded")),
        (ctx.t("plugins.errors"), info.errors),
        (ctx.t("plugins.commands"), " ".join(spec.name for spec in info.commands) or "-"),
        (ctx.t("plugins.handlers"), ", ".join(spec.name for spec in info.events) or "-"),
    ]
    await ctx.respond(ctx.fmt.block(name, pairs))


async def _toggle(ctx: Context, enabled: bool) -> None:
    name = (ctx.args.get(0) or "").lower()
    manager = ctx.app.plugins
    is_plugin = name in manager.plugins or name in manager.discover_builtin() or name in manager.discover_external()
    if is_plugin and not ctx.args.flag("command"):
        try:
            await manager.set_enabled(name, enabled)
        except PluginError as error:
            raise UserError("plugins.failed", error=str(error)) from error
        key = "plugins.enabled" if enabled else "plugins.disabled_now"
        await ctx.respond(ctx.t(key, name=name))
        return
    spec = ctx.app.registry.resolve(name)
    if spec is None:
        raise UserError("plugins.unknown_target", name=name)
    if not enabled and spec.name in PROTECTED_COMMANDS:
        raise UserError("plugins.protected", name=spec.name)
    await ctx.app.repos.commands.set_override(spec.name, enabled=enabled)
    await ctx.app.reload_overrides()
    await ctx.respond(ctx.t("command.enabled" if enabled else "command.disabled", name=spec.name))


@command(
    "enable",
    usage="<plugin|command> [--command]",
    description="Enable a plugin or a command",
    description_fa="فعال کردن افزونه یا دستور",
    category=CATEGORY,
    min_args=1,
)
async def enable_command(ctx: Context) -> None:
    """Enable a plugin (loads it) or a command."""
    await _toggle(ctx, True)


@command(
    "disable",
    usage="<plugin|command> [--command]",
    description="Disable a plugin or a command",
    description_fa="غیرفعال کردن افزونه یا دستور",
    category=CATEGORY,
    min_args=1,
)
async def disable_command(ctx: Context) -> None:
    """Disable a plugin (unloads it) or a command."""
    await _toggle(ctx, False)


@command(
    "reload",
    usage="<plugin|all>",
    description="Reload a plugin from disk without restarting",
    description_fa="بارگذاری دوباره افزونه بدون راه‌اندازی مجدد",
    category=CATEGORY,
    min_args=1,
)
async def reload_command(ctx: Context) -> None:
    """Reload one plugin or every loaded plugin except ``system``."""
    target = (ctx.args.get(0) or "").lower()
    manager = ctx.app.plugins
    names = [name for name, info in manager.plugins.items() if info.loaded and name != "system"]
    if target == "system":
        raise UserError("plugins.reload_system")
    if target != "all":
        names = [target]
    ok, failed = [], []
    for name in names:
        try:
            await manager.reload(name)
            ok.append(name)
        except PluginError as error:
            failed.append(f"{name}: {error}")
    await ctx.app.reload_overrides()
    lines = ctx.fmt.bullets([f"✅ {name}" for name in ok] + [f"❌ {item}" for item in failed])
    await ctx.respond(ctx.fmt.section(ctx.t("plugins.reloaded"), lines))


@command(
    "restart",
    description="Restart the userbot process",
    description_fa="راه‌اندازی مجدد ربات",
    category=CATEGORY,
)
async def restart_command(ctx: Context) -> None:
    """Stop listening and re-execute the process."""
    await ctx.respond(ctx.t("system.restarting"))
    await ctx.app.repos.state.set("restart_chat", {"chat": ctx.chat_guid, "message": ctx.response_id})
    ctx.app.request_stop("restart")


@command(
    "shutdown",
    description="Stop the userbot",
    description_fa="خاموش کردن ربات",
    category=CATEGORY,
)
async def shutdown_command(ctx: Context) -> None:
    """Stop listening and exit."""
    await ctx.respond(ctx.t("system.shutting_down"))
    ctx.app.request_stop("shutdown")


@command(
    "config",
    aliases=["cfg"],
    usage="[key] [value] | reset <key>",
    description="Show or change runtime settings",
    description_fa="نمایش یا تغییر تنظیمات",
    category=CATEGORY,
)
async def config_command(ctx: Context) -> None:
    """List, read, set or reset preferences (validated)."""
    prefs = ctx.app.prefs
    key = ctx.args.get(0)
    if key is None:
        lines = [f"`{name}` = {prefs.get(name)}" for name in PREFERENCES]
        await ctx.respond(ctx.fmt.section(ctx.t("config.title"), lines))
        return
    if key == "reset":
        name = ctx.args.get(1) or ""
        if name not in PREFERENCES:
            raise UserError("config.unknown", name=name)
        value = await prefs.reset(name)
        ctx.app.apply_prefs()
        await ctx.respond(ctx.t("config.reset", name=name, value=value))
        return
    if key not in PREFERENCES:
        raise UserError("config.unknown", name=key)
    if len(ctx.args) == 1:
        spec = PREFERENCES[key]
        choices = f" ({', '.join(map(str, spec.choices))})" if spec.choices else ""
        await ctx.respond(f"`{key}` = {prefs.get(key)}{choices}\n{spec.description}")
        return
    try:
        value = await prefs.set(key, ctx.args.text_after(1))
    except ValueError as error:
        raise UserError("error.invalid_value", detail=str(error)) from error
    ctx.app.apply_prefs()
    await ctx.respond(ctx.t("config.set", name=key, value=value))


@command(
    "setprefix",
    usage="<prefix> [prefix...]",
    description="Set the command prefixes",
    description_fa="تنظیم پیشوند دستورها",
    category=CATEGORY,
    min_args=1,
)
async def setprefix_command(ctx: Context) -> None:
    """Replace the prefixes."""
    try:
        value = await ctx.app.prefs.set("prefixes", ctx.args.args)
    except ValueError as error:
        raise UserError("error.invalid_value", detail=str(error)) from error
    await ctx.respond(ctx.t("prefix.set", prefixes=" ".join(value)))


@command(
    "prefix",
    description="Show the command prefixes",
    description_fa="نمایش پیشوندهای دستور",
    category=CATEGORY,
    permission=Level.SUDO,
)
async def prefix_command(ctx: Context) -> None:
    """Current prefixes."""
    await ctx.respond(ctx.t("prefix.show", prefixes=" ".join(f"`{item}`" for item in ctx.app.prefixes)))


@command(
    "language",
    aliases=["lang", "زبان"],
    usage="[fa|en]",
    description="Show or change the interface language",
    description_fa="نمایش یا تغییر زبان",
    category=CATEGORY,
)
async def language_command(ctx: Context) -> None:
    """Switch between Persian and English."""
    choice = ctx.args.get(0)
    if choice is None:
        await ctx.respond(ctx.t("language.show", lang=ctx.lang))
        return
    try:
        await ctx.app.prefs.set("language", choice.lower())
    except ValueError as error:
        raise UserError("error.invalid_value", detail=str(error)) from error
    await ctx.respond(ctx.t("language.set"))


@command(
    "theme",
    usage="[boxed|minimal|plain]",
    description="Show or change the output style",
    description_fa="نمایش یا تغییر سبک خروجی",
    category=CATEGORY,
)
async def theme_command(ctx: Context) -> None:
    """Switch output theme."""
    choice = ctx.args.get(0)
    if choice is None:
        await ctx.respond(ctx.t("theme.show", theme=ctx.app.prefs.get("theme")))
        return
    try:
        await ctx.app.prefs.set("theme", choice.lower())
    except ValueError as error:
        raise UserError("error.invalid_value", detail=str(error)) from error
    await ctx.respond(ctx.fmt.section(ctx.t("theme.set"), ctx.fmt.kv([("theme", choice.lower())])))


@command(
    "debug",
    usage="[on|off]",
    description="Toggle debug logging",
    description_fa="روشن یا خاموش کردن لاگ اشکال‌زدایی",
    category=CATEGORY,
)
async def debug_command(ctx: Context) -> None:
    """Switch log level between DEBUG and the configured level."""
    choice = (ctx.args.get(0) or "").lower()
    current = logging.getLogger("userbot").level == logging.DEBUG
    enable = not current if choice not in ("on", "off") else choice == "on"
    set_level("DEBUG" if enable else ctx.app.settings.log_level)
    await ctx.respond(ctx.t("debug.on" if enable else "debug.off"))


@command(
    "confirm",
    usage="[code]",
    description="Confirm the pending destructive action",
    description_fa="تایید عملیات حساس در انتظار",
    category=CATEGORY,
    permission=Level.SUDO,
)
async def confirm_command(ctx: Context) -> None:
    """Run the pending action of this user in this chat."""
    pending = ctx.app.confirmations.pop(ctx.chat_guid, ctx.author_guid, ctx.args.get(0))
    if pending is None:
        await ctx.respond(ctx.t("confirm.none"))
        return
    result = await pending.action()
    if result is not None:
        await ctx.respond(result or ctx.t("confirm.done"))


@command(
    "abort",
    description="Cancel the pending destructive action",
    description_fa="لغو عملیات در انتظار تایید",
    category=CATEGORY,
    permission=Level.SUDO,
)
async def abort_command(ctx: Context) -> None:
    """Drop the pending action."""
    dropped = ctx.app.confirmations.cancel(ctx.chat_guid, ctx.author_guid)
    await ctx.respond(ctx.t("confirm.aborted") if dropped else ctx.t("confirm.none"))


@command(
    "sudo",
    usage="list | add <user> | del <user>",
    description="Manage trusted accounts that may use sudo commands",
    description_fa="مدیریت حساب‌های مورد اعتماد (sudo)",
    category=CATEGORY,
)
async def sudo_command(ctx: Context) -> None:
    """Grant or revoke the sudo level."""
    action = (ctx.args.get(0) or "list").lower()
    repo = ctx.app.repos.sudo
    if action == "list":
        users = await repo.all()
        lines = [f"`{guid}` ({Level(level).name.lower()})" for guid, level in users.items()]
        await ctx.respond(ctx.fmt.section(ctx.t("sudo.title", count=len(users)), lines or [ctx.t("sudo.empty")]))
        return
    if action not in ("add", "del"):
        raise UserError("error.usage", usage=f"{ctx.prefix}sudo list | add <user> | del <user>")
    guid = await ctx.require_user(1)
    if guid == ctx.app.client.guid:
        raise UserError("sudo.self")
    if action == "add":
        level = parse_level(ctx.args.get(2) or "sudo")
        await repo.add(guid, int(min(level, Level.SUDO)))
        text = ctx.t("sudo.added", user=short_guid(guid))
    else:
        removed = await repo.remove(guid)
        text = ctx.t("sudo.removed", user=short_guid(guid)) if removed else ctx.t("error.not_found")
    await ctx.app.permissions.load(repo)
    await ctx.respond(text)


@command(
    "cache",
    usage="[clear]",
    description="Cache statistics, or clear the cache",
    description_fa="آمار حافظه موقت یا پاک کردن آن",
    category=CATEGORY,
)
async def cache_command(ctx: Context) -> None:
    """Show or clear the in-memory cache."""
    if ctx.args.get(0) == "clear":
        removed = ctx.app.cache.invalidate()
        await ctx.respond(ctx.t("cache.cleared", count=removed))
        return
    stats = ctx.app.cache.stats()
    await ctx.respond(ctx.fmt.block(ctx.t("cache.title"), list(stats.items())))


@command(
    "install",
    usage="(reply to a .py file)",
    description="Review and install a third-party plugin after explicit confirmation",
    description_fa="بررسی و نصب افزونه شخص ثالث پس از تایید صریح",
    category=CATEGORY,
    requires_reply=True,
)
async def install_command(ctx: Context) -> None:
    """Stage the replied plugin file, show its digest, and install it only after ``.confirm``."""
    replied = await ctx.require_reply()
    data, info = await download_media(ctx, replied, progress=False)
    file_name = str(info.get("file_name") or "")
    try:
        staged = ctx.app.plugins.stage(file_name, data)
    except PluginError as error:
        raise UserError("plugins.failed", error=str(error)) from error

    async def approve() -> str:
        try:
            loaded = await ctx.app.plugins.approve(staged.name, staged.sha256)
        except PluginError as error:
            return ctx.t("plugins.failed", error=str(error))
        return ctx.t("install.done", name=loaded.name, count=len(loaded.commands))

    description = ctx.t(
        "install.review",
        name=staged.name,
        size=staged.size,
        sha=staged.sha256[:16],
        commands=", ".join(staged.commands) or "-",
    )
    await ctx.confirm(description, approve)


@command(
    "uninstall",
    usage="<plugin>",
    description="Remove a third-party plugin and revoke its approval",
    description_fa="حذف افزونه شخص ثالث و لغو تایید آن",
    category=CATEGORY,
    min_args=1,
)
async def uninstall_command(ctx: Context) -> None:
    """Uninstall after confirmation."""
    name = (ctx.args.get(0) or "").lower()

    async def remove() -> str:
        try:
            await ctx.app.plugins.uninstall(name)
        except PluginError as error:
            return ctx.t("plugins.failed", error=str(error))
        return ctx.t("uninstall.done", name=name)

    await ctx.confirm(ctx.t("uninstall.review", name=name), remove)


async def setup(plugin: PluginHandle) -> None:
    """Announce a finished restart in the chat that requested it."""
    app = plugin.app
    marker = await app.repos.state.get("restart_chat")
    if not marker:
        return
    await app.repos.state.delete("restart_chat")

    async def announce() -> None:
        for _ in range(30):
            if app.client.guid:
                break
            await asyncio.sleep(1)
        lang = str(app.prefs.get("language"))
        text = app.i18n.get(lang, "system.restarted", time=time.strftime("%H:%M:%S"))
        try:
            await app.client.send_text(str(marker["chat"]), text)
        except Exception:
            logger.debug("Could not announce the restart", exc_info=True)

    plugin.spawn(announce(), "restart-notice")
