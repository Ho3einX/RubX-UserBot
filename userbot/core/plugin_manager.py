"""Plugin discovery, loading, unloading, reloading and the third-party trust boundary.

Built-in plugins are the packages under :mod:`userbot.plugins`. Third-party
plugins are single ``.py`` files in ``storage/plugins``. A third-party file is
never imported unless the owner approved its exact SHA-256 digest (see
:meth:`PluginManager.stage` and :meth:`PluginManager.approve`); a file whose
content changed after approval is refused.

A plugin module declares metadata::

    PLUGIN_NAME = "example"
    PLUGIN_VERSION = "1.0.0"
    PLUGIN_AUTHOR = "Someone"
    PLUGIN_DESCRIPTION = "What it does"
    PLUGIN_DEPENDS = ("system",)
    PLUGIN_CONFIG = {"greeting": "hi"}
    PLUGIN_STRINGS = {"fa": {...}, "en": {...}}

and any number of ``@command`` and ``@on_message`` functions, plus optional
``async def setup(plugin)`` and ``async def teardown(plugin)`` hooks.
"""

from __future__ import annotations

import hashlib
import importlib
import importlib.util
import inspect
import logging
import pkgutil
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Any

from userbot.core.command import COMMAND_ATTR, EVENT_ATTR, CommandSpec, EventSpec, RegistryError

if TYPE_CHECKING:
    from userbot.core.app import Application

__all__ = ["BUILTIN_PACKAGE", "PluginError", "PluginHandle", "PluginInfo", "PluginManager", "StagedPlugin"]

logger = logging.getLogger(__name__)

BUILTIN_PACKAGE = "userbot.plugins"
EXTERNAL_PREFIX = "userbot_external_"
_NAME = re.compile(r"^[a-z][a-z0-9_]{1,31}$")
_VERSION = re.compile(r"^\d+\.\d+(\.\d+)?([a-z0-9.+-]*)$")
MAX_PLUGIN_BYTES = 256_000


class PluginError(Exception):
    """A plugin could not be found, validated, loaded or unloaded."""


@dataclass
class PluginInfo:
    """Metadata and runtime state of one plugin."""

    name: str
    version: str = "0.0.0"
    author: str = ""
    description: str = ""
    depends: tuple[str, ...] = ()
    builtin: bool = True
    path: str = ""
    loaded: bool = False
    enabled: bool = True
    error: str | None = None
    loaded_at: float | None = None
    commands: list[CommandSpec] = field(default_factory=list)
    events: list[EventSpec] = field(default_factory=list)
    module: ModuleType | None = field(default=None, repr=False)
    errors: int = 0


@dataclass
class StagedPlugin:
    """A third-party plugin file waiting for the owner's approval."""

    name: str
    sha256: str
    size: int
    path: Path
    commands: list[str]


class PluginHandle:
    """What a plugin's ``setup``/``teardown`` hooks and handlers receive.

    Gives scoped access to configuration, logging, translations and
    background tasks that are cancelled when the plugin unloads.
    """

    def __init__(self, app: Application, info: PluginInfo, defaults: dict[str, Any]) -> None:
        self.app = app
        self.info = info
        self.defaults = dict(defaults)
        self.logger = logging.getLogger(f"userbot.plugins.{info.name}")

    @property
    def name(self) -> str:
        """Plugin name."""
        return self.info.name

    async def get_config(self) -> dict[str, Any]:
        """Stored configuration merged over the plugin defaults."""
        stored = await self.app.repos.plugins.get_config(self.name)
        return {**self.defaults, **stored}

    async def set_config(self, key: str, value: Any) -> None:
        """Change one configuration key (must exist in ``PLUGIN_CONFIG``)."""
        if key not in self.defaults:
            raise KeyError(key)
        stored = await self.app.repos.plugins.get_config(self.name)
        stored[key] = value
        await self.app.repos.plugins.set_config(self.name, stored)

    def spawn(self, coro: Any, name: str) -> Any:
        """Start a background task owned by this plugin."""
        return self.app.tasks.spawn(coro, name, owner=f"plugin:{self.name}")


class PluginManager:
    """Loads plugins into the command registry and the event bus of an application."""

    def __init__(self, app: Application, external_dir: Path | None = None) -> None:
        self.app = app
        self.external_dir = external_dir
        self.plugins: dict[str, PluginInfo] = {}
        self.handles: dict[str, PluginHandle] = {}
        self.staged: dict[str, StagedPlugin] = {}

    def discover_builtin(self) -> list[str]:
        """Names of the built-in plugin packages."""
        package = importlib.import_module(BUILTIN_PACKAGE)
        return sorted(
            item.name for item in pkgutil.iter_modules(package.__path__) if item.ispkg and _NAME.match(item.name)
        )

    def discover_external(self) -> list[str]:
        """Names of third-party plugin files present on disk (approved or not)."""
        if self.external_dir is None or not self.external_dir.is_dir():
            return []
        return sorted(path.stem for path in self.external_dir.glob("*.py") if _NAME.match(path.stem))

    async def load_all(self) -> dict[str, str | None]:
        """Load every enabled built-in plugin and every trusted third-party plugin.

        Plugins are loaded in dependency order; a plugin whose dependency
        failed is skipped. Returns ``{name: error or None}``.
        """
        states = await self.app.repos.plugins.states()
        trusted = await self.app.repos.plugins.trusted()
        candidates: dict[str, bool] = {name: True for name in self.discover_builtin()}
        for name in self.discover_external():
            if name in candidates:
                logger.warning("Third-party plugin %s shadows a built-in plugin and is ignored", name)
                continue
            if name not in trusted:
                logger.warning("Third-party plugin %s is not approved; skipped", name)
                continue
            candidates[name] = False
        results: dict[str, str | None] = {}
        pending = [name for name in candidates if states.get(name, True)]
        for name in candidates:
            if not states.get(name, True):
                self.plugins[name] = PluginInfo(name=name, builtin=candidates[name], enabled=False)
        progress = True
        while pending and progress:
            progress = False
            for name in list(pending):
                info = self._peek_depends(name, candidates[name])
                missing = [dep for dep in info if dep not in self.plugins or not self.plugins[dep].loaded]
                if any(dep in pending for dep in missing):
                    continue
                pending.remove(name)
                progress = True
                try:
                    await self.load(name)
                    results[name] = None
                except PluginError as error:
                    results[name] = str(error)
                    logger.error("Plugin %s failed to load: %s", name, error)
        for name in pending:
            results[name] = "circular dependency"
            logger.error("Plugin %s has a circular dependency", name)
        return results

    def _peek_depends(self, name: str, builtin: bool) -> tuple[str, ...]:
        """Declared dependencies without importing third-party code twice."""
        if not builtin:
            return ()
        try:
            module = importlib.import_module(f"{BUILTIN_PACKAGE}.{name}")
        except Exception:
            return ()
        return tuple(getattr(module, "PLUGIN_DEPENDS", ()))

    def _import_builtin(self, name: str, reload: bool) -> ModuleType:
        module_name = f"{BUILTIN_PACKAGE}.{name}"
        if reload:
            for key in [key for key in sys.modules if key == module_name or key.startswith(module_name + ".")]:
                del sys.modules[key]
        importlib.invalidate_caches()
        return importlib.import_module(module_name)

    async def _import_external(self, name: str) -> ModuleType:
        if self.external_dir is None:
            raise PluginError("third-party plugins are not configured")
        path = self.external_dir / f"{name}.py"
        if not path.is_file():
            raise PluginError(f"plugin file {path.name} not found")
        trusted = (await self.app.repos.plugins.trusted()).get(name)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if trusted is None:
            raise PluginError(f"plugin {name} is not approved")
        if trusted["sha256"] != digest:
            raise PluginError(f"plugin {name} changed since it was approved; approve it again")
        module_name = f"{EXTERNAL_PREFIX}{name}"
        sys.modules.pop(module_name, None)
        spec = importlib.util.spec_from_file_location(module_name, path)
        if spec is None or spec.loader is None:
            raise PluginError(f"cannot import {path.name}")
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        try:
            spec.loader.exec_module(module)
        except Exception as error:
            sys.modules.pop(module_name, None)
            raise PluginError(f"import failed: {type(error).__name__}: {error}") from error
        return module

    @staticmethod
    def _collect(module: ModuleType) -> tuple[list[CommandSpec], list[EventSpec]]:
        """Command and event specs defined in a module and its already-imported submodules."""
        modules = [module]
        prefix = module.__name__ + "."
        modules.extend(sys.modules[key] for key in sorted(sys.modules) if key.startswith(prefix))
        commands: dict[int, CommandSpec] = {}
        events: dict[int, EventSpec] = {}
        for item in modules:
            for value in vars(item).values():
                spec = getattr(value, COMMAND_ATTR, None)
                if isinstance(spec, CommandSpec):
                    commands[id(spec)] = spec
                event = getattr(value, EVENT_ATTR, None)
                if isinstance(event, EventSpec):
                    events[id(event)] = event
        return list(commands.values()), sorted(events.values(), key=lambda spec: spec.priority)

    @staticmethod
    def _validate(name: str, module: ModuleType) -> dict[str, Any]:
        """Check metadata of a module; returns it.

        Raises:
            PluginError: Missing or malformed metadata.
        """
        meta = {
            "name": getattr(module, "PLUGIN_NAME", None),
            "version": getattr(module, "PLUGIN_VERSION", None),
            "author": getattr(module, "PLUGIN_AUTHOR", ""),
            "description": getattr(module, "PLUGIN_DESCRIPTION", ""),
            "depends": tuple(getattr(module, "PLUGIN_DEPENDS", ())),
            "config": getattr(module, "PLUGIN_CONFIG", {}),
            "strings": getattr(module, "PLUGIN_STRINGS", {}),
        }
        if meta["name"] != name:
            raise PluginError(f"PLUGIN_NAME must be {name!r}")
        if not isinstance(meta["version"], str) or not _VERSION.match(meta["version"]):
            raise PluginError("PLUGIN_VERSION must look like 1.0.0")
        if not isinstance(meta["author"], str) or not isinstance(meta["description"], str):
            raise PluginError("PLUGIN_AUTHOR and PLUGIN_DESCRIPTION must be strings")
        if not isinstance(meta["config"], dict) or not isinstance(meta["strings"], dict):
            raise PluginError("PLUGIN_CONFIG and PLUGIN_STRINGS must be dictionaries")
        for hook in ("setup", "teardown"):
            func = getattr(module, hook, None)
            if func is not None and not inspect.iscoroutinefunction(func):
                raise PluginError(f"{hook} must be an async function")
        return meta

    async def load(self, name: str, *, reload: bool = False) -> PluginInfo:
        """Import, validate and register one plugin.

        Raises:
            PluginError: Not found, invalid, a dependency is missing, a command
                name collides, or ``setup`` failed. Nothing stays registered.
        """
        if not _NAME.match(name):
            raise PluginError(f"invalid plugin name {name!r}")
        current = self.plugins.get(name)
        if current is not None and current.loaded:
            raise PluginError(f"plugin {name} is already loaded")
        builtin = name in self.discover_builtin()
        try:
            module = self._import_builtin(name, reload) if builtin else await self._import_external(name)
        except PluginError:
            raise
        except Exception as error:
            raise PluginError(f"import failed: {type(error).__name__}: {error}") from error
        meta = self._validate(name, module)
        missing = [dep for dep in meta["depends"] if dep not in self.plugins or not self.plugins[dep].loaded]
        if missing:
            raise PluginError(f"missing dependencies: {', '.join(missing)}")
        commands, events = self._collect(module)
        for spec in commands:
            if not inspect.iscoroutinefunction(spec.func):
                raise PluginError(f"command {spec.name} must be an async function")
            spec.plugin = name
            spec.category = spec.category or name
        for event in events:
            if not inspect.iscoroutinefunction(event.func):
                raise PluginError(f"handler {event.name} must be an async function")
            event.plugin = name
        info = PluginInfo(
            name=name,
            version=meta["version"],
            author=meta["author"],
            description=meta["description"],
            depends=meta["depends"],
            builtin=builtin,
            path=str(getattr(module, "__file__", "")),
            commands=commands,
            events=events,
            module=module,
        )
        registered: list[str] = []
        try:
            for spec in commands:
                self.app.registry.add(spec)
                registered.append(spec.name)
        except RegistryError as error:
            for command_name in registered:
                self.app.registry.remove(command_name)
            raise PluginError(str(error)) from error
        handle = PluginHandle(self.app, info, meta["config"])
        self.app.i18n.add(meta["strings"])
        setup = getattr(module, "setup", None)
        if setup is not None:
            try:
                await setup(handle)
            except Exception as error:
                for command_name in registered:
                    self.app.registry.remove(command_name)
                self.app.tasks.cancel_owner(f"plugin:{name}")
                raise PluginError(f"setup failed: {type(error).__name__}: {error}") from error
        info.loaded = True
        info.loaded_at = time.time()
        self.plugins[name] = info
        self.handles[name] = handle
        self.app.events.subscribe(name, events)
        logger.info("Loaded plugin %s %s (%d commands, %d handlers)", name, info.version, len(commands), len(events))
        return info

    def dependents(self, name: str) -> list[str]:
        """Loaded plugins that depend on ``name``."""
        return [info.name for info in self.plugins.values() if info.loaded and name in info.depends]

    async def unload(self, name: str, *, force: bool = False) -> None:
        """Run ``teardown``, cancel the plugin's tasks and unregister everything.

        Raises:
            PluginError: Not loaded, or other loaded plugins depend on it.
        """
        info = self.plugins.get(name)
        if info is None or not info.loaded:
            raise PluginError(f"plugin {name} is not loaded")
        users = self.dependents(name)
        if users and not force:
            raise PluginError(f"required by: {', '.join(users)}")
        teardown = getattr(info.module, "teardown", None) if info.module else None
        handle = self.handles.pop(name, None)
        if teardown is not None and handle is not None:
            try:
                await teardown(handle)
            except Exception:
                logger.error("Plugin %s teardown failed", name, exc_info=True)
        self.app.tasks.cancel_owner(f"plugin:{name}")
        self.app.events.unsubscribe(name)
        self.app.registry.remove_plugin(name)
        info.loaded = False
        info.module = None
        info.commands = []
        info.events = []
        logger.info("Unloaded plugin %s", name)

    async def reload(self, name: str) -> PluginInfo:
        """Unload and load a plugin again from disk; on failure it stays unloaded with the error recorded."""
        info = self.plugins.get(name)
        if info is None or not info.loaded:
            raise PluginError(f"plugin {name} is not loaded")
        await self.unload(name, force=True)
        try:
            return await self.load(name, reload=True)
        except PluginError as error:
            self.plugins[name].error = str(error)
            raise

    async def set_enabled(self, name: str, enabled: bool) -> None:
        """Persistently enable (load) or disable (unload) a plugin."""
        known = set(self.discover_builtin()) | set(self.discover_external()) | set(self.plugins)
        if name not in known:
            raise PluginError(f"unknown plugin {name}")
        if name == "system" and not enabled:
            raise PluginError("the system plugin cannot be disabled")
        info = self.plugins.get(name)
        if enabled:
            if info is None or not info.loaded:
                await self.load(name)
        elif info is not None and info.loaded:
            await self.unload(name)
        await self.app.repos.plugins.set_enabled(name, enabled)
        if name in self.plugins:
            self.plugins[name].enabled = enabled

    def record_error(self, name: str) -> None:
        """Count a runtime error raised by a plugin's code."""
        info = self.plugins.get(name)
        if info is not None:
            info.errors += 1

    def stage(self, file_name: str, data: bytes) -> StagedPlugin:
        """Write a third-party plugin to a pending area for review; it is not imported.

        Raises:
            PluginError: Bad name, too large, not UTF-8, invalid Python, or
                shadows a built-in plugin.
        """
        if self.external_dir is None:
            raise PluginError("third-party plugins are not configured")
        name = Path(file_name).stem.lower()
        if not file_name.endswith(".py") or not _NAME.match(name):
            raise PluginError("plugin file must be named like my_plugin.py")
        if name in self.discover_builtin():
            raise PluginError("a built-in plugin already has this name")
        if len(data) > MAX_PLUGIN_BYTES:
            raise PluginError("plugin file is too large")
        try:
            source = data.decode("utf-8")
            compile(source, file_name, "exec")
        except (UnicodeDecodeError, SyntaxError) as error:
            raise PluginError(f"invalid plugin source: {error}") from error
        pending_dir = self.external_dir / ".pending"
        pending_dir.mkdir(parents=True, exist_ok=True)
        path = pending_dir / f"{name}.py"
        path.write_bytes(data)
        commands = re.findall(r"@command\(\s*[\"']([^\"']+)[\"']", source)
        staged = StagedPlugin(name, hashlib.sha256(data).hexdigest(), len(data), path, commands)
        self.staged[name] = staged
        return staged

    async def approve(self, name: str, sha256: str) -> PluginInfo:
        """Trust a staged plugin with exactly this digest, install it and load it."""
        if self.external_dir is None:
            raise PluginError("third-party plugins are not configured")
        staged = self.staged.get(name)
        if staged is None or staged.sha256 != sha256:
            raise PluginError("nothing staged under this name and digest")
        data = staged.path.read_bytes()
        if hashlib.sha256(data).hexdigest() != sha256:
            raise PluginError("staged file changed; stage it again")
        target = self.external_dir / f"{name}.py"
        if name in self.plugins and self.plugins[name].loaded:
            await self.unload(name, force=True)
        target.write_bytes(data)
        staged.path.unlink(missing_ok=True)
        del self.staged[name]
        await self.app.repos.plugins.trust(name, sha256, target.name)
        await self.app.repos.plugins.set_enabled(name, True)
        return await self.load(name)

    async def uninstall(self, name: str) -> None:
        """Unload a third-party plugin, delete its file and revoke its trust."""
        if name in self.discover_builtin():
            raise PluginError("built-in plugins cannot be uninstalled; disable them instead")
        if self.external_dir is None:
            raise PluginError("third-party plugins are not configured")
        if name in self.plugins and self.plugins[name].loaded:
            await self.unload(name)
        path = self.external_dir / f"{name}.py"
        existed = path.is_file()
        path.unlink(missing_ok=True)
        revoked = await self.app.repos.plugins.untrust(name)
        self.plugins.pop(name, None)
        if not existed and not revoked:
            raise PluginError(f"plugin {name} is not installed")

    async def shutdown(self) -> None:
        """Unload every plugin, dependents first."""
        for name in reversed(list(self.plugins)):
            info = self.plugins.get(name)
            if info is not None and info.loaded:
                try:
                    await self.unload(name, force=True)
                except PluginError:
                    logger.error("Could not unload %s", name, exc_info=True)
