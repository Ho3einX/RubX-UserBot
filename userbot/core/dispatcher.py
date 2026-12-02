"""Routing of incoming RubX message updates to commands and plugin message handlers.

RubX delivers every message update to :meth:`Dispatcher.handle_update`
through one ``MessageUpdates`` handler. Only new messages are processed. A
message that starts with a configured prefix and names a known command runs
that command after permission, chat-type, reply, argument and cooldown
checks; every message is then offered to plugin message handlers in priority
order. Failures are contained per command and per handler.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from rubx import exceptions

from userbot.config.permissions import Level
from userbot.core.args import UsageError, parse_args, split_command
from userbot.core.command import CommandSpec, EventSpec
from userbot.core.context import Context, MessageEvent, StopPropagation, UserError, chat_type_of
from userbot.core.ratelimit import Cooldowns

if TYPE_CHECKING:
    from rubx.types import Update

    from userbot.core.app import Application

__all__ = ["Dispatcher", "EventBus", "Metric"]

logger = logging.getLogger(__name__)

EVENT_TIMEOUT = 30.0


@dataclass
class Metric:
    """Timing statistics of one command or handler."""

    calls: int = 0
    errors: int = 0
    total_ms: float = 0.0
    max_ms: float = 0.0

    def add(self, elapsed_ms: float, failed: bool) -> None:
        """Record one run."""
        self.calls += 1
        self.errors += int(failed)
        self.total_ms += elapsed_ms
        self.max_ms = max(self.max_ms, elapsed_ms)

    @property
    def average_ms(self) -> float:
        """Mean duration."""
        return self.total_ms / self.calls if self.calls else 0.0


@dataclass
class EventBus:
    """Message handlers of loaded plugins, kept in priority order."""

    _by_plugin: dict[str, list[EventSpec]] = field(default_factory=dict)
    _ordered: list[EventSpec] = field(default_factory=list)

    def subscribe(self, plugin: str, specs: list[EventSpec]) -> None:
        """Add the handlers of a plugin."""
        self._by_plugin[plugin] = list(specs)
        self._rebuild()

    def unsubscribe(self, plugin: str) -> None:
        """Remove the handlers of a plugin."""
        self._by_plugin.pop(plugin, None)
        self._rebuild()

    def _rebuild(self) -> None:
        self._ordered = sorted(
            (spec for specs in self._by_plugin.values() for spec in specs), key=lambda spec: spec.priority
        )

    def handlers(self) -> list[EventSpec]:
        """Every handler, lowest priority value first."""
        return list(self._ordered)

    def __len__(self) -> int:
        return len(self._ordered)


class Dispatcher:
    """Turns updates into command runs and handler calls."""

    def __init__(self, app: Application, max_concurrency: int = 32) -> None:
        self.app = app
        self.cooldowns = Cooldowns()
        self.semaphore = asyncio.Semaphore(max_concurrency)
        self.updates = 0
        self.commands_run = 0
        self.command_metrics: dict[str, Metric] = {}
        self.event_metrics: dict[str, Metric] = {}

    async def handle_update(self, update: Update) -> None:
        """Entry point registered with RubX; never raises."""
        async with self.semaphore:
            try:
                await self._process(update)
            except Exception:
                logger.error("Unhandled error while processing an update", exc_info=True)

    async def _process(self, update: Update) -> None:
        action = update.action
        if action and action != "New":
            return
        if update.message is None:
            return
        self.updates += 1
        text = update.text if isinstance(update.text, str) else ""
        if update.is_me and self.app.client.is_own_echo(str(update.object_guid), update.message_id, text):
            return
        handled = False
        if text:
            handled = await self._try_command(update, text)
        await self._run_events(update, handled)

    async def _try_command(self, update: Update, text: str) -> bool:
        parts = split_command(text, self.app.prefixes)
        if parts is None:
            return False
        prefix, name, rest = parts
        level = self.app.permissions.level_of(update)
        spec = self.app.registry.resolve(name)
        if spec is None:
            if level >= Level.OWNER:
                await self._suggest(update, prefix, name)
                return True
            return False
        override = self.app.command_overrides.get(spec.name, {})
        required = Level(override["permission"]) if override.get("permission") is not None else spec.permission
        if level < required:
            return False
        ctx = Context(self.app, update, spec, parse_args(rest), prefix, name, level)
        if not override.get("enabled", True):
            await ctx.respond(ctx.t("error.command_disabled", name=spec.name))
            return True
        problem = self._precheck(ctx, spec)
        if problem is not None:
            await ctx.respond(problem)
            return True
        wait = self._cooldown(ctx, spec, override)
        if wait > 0:
            if level >= Level.SUDO:
                await ctx.respond(ctx.t("error.cooldown", seconds=f"{wait:.0f}"))
            return True
        await self.execute(ctx)
        return True

    async def _suggest(self, update: Update, prefix: str, name: str) -> None:
        suggestions = self.app.registry.suggest(name)
        if not suggestions:
            return
        lang = str(self.app.prefs.get("language"))
        names = ", ".join(f"{prefix}{item}" for item in suggestions)
        text = self.app.i18n.get(lang, "error.unknown_command", name=f"{prefix}{name}", suggestions=names)
        try:
            await self.app.client.send_text(str(update.object_guid), text, reply_to=str(update.message_id))
        except exceptions.RubXError:
            logger.debug("Could not send suggestions", exc_info=True)

    def _precheck(self, ctx: Context, spec: CommandSpec) -> str | None:
        """Chat type, reply and argument requirements; returns an error text or ``None``."""
        if spec.chat_types is not None and ctx.chat_type not in spec.chat_types:
            kinds = ", ".join(ctx.t(f"chat.{kind}") for kind in sorted(spec.chat_types))
            return ctx.t("error.chat_type", kinds=kinds)
        if spec.requires_reply and not ctx.reply_message_id:
            return ctx.t("error.reply_required")
        if len(ctx.args) < spec.min_args:
            return ctx.t("error.usage", usage=ctx.usage())
        return None

    def _cooldown(self, ctx: Context, spec: CommandSpec, override: dict[str, Any]) -> float:
        """Seconds the author must still wait; the owner is never throttled by cooldowns."""
        if ctx.level >= Level.OWNER:
            return 0.0
        cooldown = max(
            float(override.get("cooldown") or spec.cooldown or 0), float(self.app.prefs.get("public_cooldown"))
        )
        key = f"{spec.name}:{ctx.chat_guid}:{ctx.author_guid}"
        wait = self.cooldowns.remaining(key, cooldown)
        if wait <= 0:
            self.cooldowns.touch(key)
        return wait

    async def execute(self, ctx: Context) -> bool:
        """Run a command with timeout and error isolation; returns whether it succeeded."""
        spec = ctx.spec
        started = time.perf_counter()
        failed = True
        try:
            timeout = float(self.app.prefs.get("command_timeout"))
            await asyncio.wait_for(spec.func(ctx), timeout)
            failed = False
        except UsageError as error:
            failed = False
            await self._safe_respond(ctx, ctx.t("error.usage", usage=ctx.usage()) + f"\n{error}")
        except UserError as error:
            failed = False
            await self._safe_respond(ctx, ctx.t(error.key, **error.values))
        except asyncio.TimeoutError:
            await self._safe_respond(ctx, ctx.t("error.timeout"))
        except exceptions.TooRequests:
            await self._safe_respond(ctx, ctx.t("error.rate_limited"))
        except exceptions.InvalidAuth:
            logger.critical("The Rubika session is no longer valid")
            await self._safe_respond(ctx, ctx.t("error.invalid_auth"))
        except exceptions.InvalidInput:
            await self._safe_respond(ctx, ctx.t("error.invalid_input"))
        except exceptions.RequestError as error:
            detail = str(error.status_det or error.status or "")
            await self._safe_respond(ctx, ctx.t("error.api", detail=detail))
        except (exceptions.NetworkError, exceptions.NoConnection):
            logger.warning("Network error in %s", spec.name)
            await self._safe_respond(ctx, ctx.t("error.network"))
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.error("Command %s failed", spec.name, exc_info=True)
            self.app.plugins.record_error(spec.plugin)
            error_id = self.app.errors.records[-1].id if self.app.errors.records else 0
            await self._safe_respond(ctx, ctx.t("error.internal", id=error_id))
        finally:
            elapsed = (time.perf_counter() - started) * 1000
            self.commands_run += 1
            self.command_metrics.setdefault(spec.name, Metric()).add(elapsed, failed)
            try:
                await self.app.repos.commands.record(spec.name, elapsed, failed)
            except Exception:
                logger.debug("Could not record stats", exc_info=True)
        return not failed

    @staticmethod
    async def _safe_respond(ctx: Context, text: str) -> None:
        try:
            await ctx.respond(text)
        except Exception:
            logger.debug("Could not deliver an error message", exc_info=True)

    async def _run_events(self, update: Update, handled: bool) -> None:
        chat_type = chat_type_of(str(update.object_guid or ""))
        own = bool(update.is_me)
        for spec in self.app.events.handlers():
            if own and not spec.include_own:
                continue
            if handled and not spec.include_commands:
                continue
            if spec.chat_types is not None and chat_type not in spec.chat_types:
                continue
            event = MessageEvent(self.app, update, spec.plugin, handled)
            started = time.perf_counter()
            failed = False
            try:
                await asyncio.wait_for(spec.func(event), EVENT_TIMEOUT)
            except StopPropagation:
                break
            except asyncio.CancelledError:
                raise
            except Exception:
                failed = True
                self.app.plugins.record_error(spec.plugin)
                logger.error("Message handler %s.%s failed", spec.plugin, spec.name, exc_info=True)
            finally:
                elapsed = (time.perf_counter() - started) * 1000
                self.event_metrics.setdefault(f"{spec.plugin}.{spec.name}", Metric()).add(elapsed, failed)
