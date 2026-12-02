"""The application object wiring every component together, plus start-up and shutdown."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from typing import TYPE_CHECKING, Any

from userbot import __version__
from userbot.core.cache import TTLCache
from userbot.core.command import CommandRegistry
from userbot.core.confirm import ConfirmationManager
from userbot.core.database import Database
from userbot.core.dispatcher import Dispatcher, EventBus
from userbot.core.http import ExternalHTTP
from userbot.core.i18n import Translator
from userbot.core.logger import ErrorTracker
from userbot.core.plugin_manager import PluginManager
from userbot.core.preferences import PermissionService, Preferences
from userbot.core.scheduler import Scheduler
from userbot.core.tasks import TaskManager
from userbot.core.terminal import print_banner, print_status
from userbot.database.repo import Repositories

if TYPE_CHECKING:
    from userbot.config.settings import Settings
    from userbot.core.client import Prompt, UserbotClient

__all__ = ["Application"]

logger = logging.getLogger(__name__)


class Application:
    """One running userbot.

    Args:
        settings: Start-up settings.
        client: The userbot client wrapping RubX.
        db: Database; defaults to the file from ``settings``.
        errors: Error tracker created by :func:`userbot.core.logger.setup_logging`.
    """

    def __init__(
        self,
        settings: Settings,
        client: UserbotClient,
        db: Database | None = None,
        errors: ErrorTracker | None = None,
    ) -> None:
        self.settings = settings
        self.client = client
        self.db = db or Database(settings.db_path)
        self.repos = Repositories(self.db)
        self.prefs = Preferences(
            self.repos.prefs, seed={"language": settings.language, "prefixes": list(settings.prefixes)}
        )
        self.i18n = Translator()
        self.registry = CommandRegistry()
        self.events = EventBus()
        self.tasks = TaskManager()
        self.scheduler = Scheduler(
            self.repos.jobs,
            self.tasks,
            timezone=lambda: str(self.prefs.get("timezone")),
            max_jobs=lambda: int(self.prefs.get("max_jobs")),
        )
        self.confirmations = ConfirmationManager()
        self.cache = TTLCache(ttl=120.0, max_size=2048)
        self.http = ExternalHTTP(settings.http_timeout, settings.external_services)
        self.errors = errors or ErrorTracker()
        self.permissions = PermissionService()
        self.dispatcher = Dispatcher(self, settings.max_concurrency)
        self.plugins = PluginManager(self, settings.plugins_dir)
        self.command_overrides: dict[str, dict[str, Any]] = {}
        self.started_at = time.time()
        self.stop_reason: str | None = None
        self._stop_task: asyncio.Task[None] | None = None
        self._closed = False
        self._attached = False

    @property
    def prefixes(self) -> list[str]:
        """Current command prefixes."""
        return list(self.prefs.get("prefixes"))

    @property
    def uptime(self) -> float:
        """Seconds since the application object was created."""
        return time.time() - self.started_at

    async def setup(self) -> dict[str, str | None]:
        """Open storage, load preferences and plugins, start the scheduler.

        Returns:
            Plugin load results (``None`` for success, else the error).
        """
        await self.db.connect()
        await self.db.migrate()
        await self.prefs.load()
        await self.reload_overrides()
        await self.permissions.load(self.repos.sudo)
        self.apply_prefs()
        results = await self.plugins.load_all()
        self.scheduler.start()
        return results

    def apply_prefs(self) -> None:
        """Push preference values into the components that cache them."""
        self.confirmations.timeout = float(self.prefs.get("confirm_timeout"))
        self.http.enabled = self.settings.external_services and bool(self.prefs.get("external_services"))

    async def reload_overrides(self) -> None:
        """Re-read per-command overrides."""
        self.command_overrides = await self.repos.commands.overrides()

    def attach(self) -> None:
        """Register the dispatcher with the RubX client (idempotent)."""
        if self._attached:
            return
        from rubx.handlers import MessageUpdates

        self.client.raw.add_handler(self.dispatcher.handle_update, MessageUpdates())
        self._attached = True

    def banner_rows(self) -> list[tuple[str, str]]:
        """Facts shown on the terminal at start-up."""
        loaded = [info.name for info in self.plugins.plugins.values() if info.loaded]
        return [
            ("Account", str(self.client.guid or "-")),
            ("Session", "string" if self.settings.session_string else self.settings.session_name),
            ("Platform", self.settings.platform),
            ("Prefixes", " ".join(self.prefixes)),
            ("Language", str(self.prefs.get("language"))),
            ("Plugins", f"{len(loaded)}: {', '.join(loaded)}"),
            ("Commands", str(len(self.registry.commands))),
            ("Handlers", str(len(self.events))),
            ("Scheduled jobs", str(len(self.scheduler.handlers)) + " kinds"),
        ]

    async def run(self, code_callback: Prompt | None = None, password_callback: Prompt | None = None) -> str:
        """Set up, log in, listen for updates until stopped; returns the stop reason."""
        results = await self.setup()
        for name, error in results.items():
            print_status(f"plugin {name}" + (f": {error}" if error else ""), ok=error is None)
        print_status("connecting to Rubika")
        await self.client.start(code_callback, password_callback)
        print_status("session ready")
        self.attach()
        await self.repos.state.set("last_start", time.time())
        print_banner(__version__, self.banner_rows())
        logger.info("Listening for updates")
        try:
            await self.client.raw.listen()
        finally:
            await self.shutdown()
        return self.stop_reason or "stopped"

    def request_stop(self, reason: str = "shutdown", delay: float = 1.0) -> None:
        """Stop listening after ``delay`` seconds so a final answer can still be delivered."""
        if self._stop_task is not None:
            return
        self.stop_reason = reason

        async def stopper() -> None:
            await asyncio.sleep(delay)
            await self.client.stop()

        self._stop_task = asyncio.get_running_loop().create_task(stopper())

    async def shutdown(self) -> None:
        """Stop everything in order (idempotent)."""
        if self._closed:
            return
        self._closed = True
        logger.info("Shutting down")
        with contextlib.suppress(Exception):
            await self.scheduler.stop()
        with contextlib.suppress(Exception):
            await self.plugins.shutdown()
        with contextlib.suppress(Exception):
            await self.tasks.shutdown()
        with contextlib.suppress(Exception):
            await self.http.close()
        with contextlib.suppress(Exception):
            await self.client.stop()
        with contextlib.suppress(Exception):
            await self.db.close()
