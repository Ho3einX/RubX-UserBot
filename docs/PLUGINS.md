# Plugin development guide

## Anatomy

A plugin is a Python module (third-party: a single file) or a package
(built-in: `userbot/plugins/<name>/`). Required metadata:

```python
PLUGIN_NAME = "weather_alerts"      must equal the file or package name: [a-z][a-z0-9_]{1,31}
PLUGIN_VERSION = "1.2.0"            semantic version
```

Optional metadata:

```python
PLUGIN_AUTHOR = "Your Name"
PLUGIN_DESCRIPTION = "One line"
PLUGIN_DEPENDS = ("system",)        plugins that must be loaded first
PLUGIN_CONFIG = {"city": "Tehran"}  defaults of per-plugin settings
PLUGIN_STRINGS = {"fa": {...}, "en": {...}}   translations merged into the translator
```

## Commands

```python
from userbot.config.permissions import Level
from userbot.core.command import command
from userbot.core.context import Context, UserError


@command(
    "greet",
    aliases=["سلام"],
    usage="<name>",
    description="Greet someone",
    description_fa="سلام کردن",
    permission=Level.SUDO,        OWNER (default), SUDO or PUBLIC
    cooldown=10,                  seconds per user and chat (owners are exempt)
    chat_types=["group"],         private, group, channel; all by default
    requires_reply=False,
    min_args=1,
)
async def greet(ctx: Context) -> None:
    name = ctx.args.rest()
    if len(name) > 50:
        raise UserError("account.too_long")
    await ctx.respond(f"Hello {name}!")
```

`ctx` gives you:

| Member | Meaning |
| --- | --- |
| `ctx.args` | `ParsedArgs`: `.args`, `.flags`, `.get(i)`, `.rest(i)`, `.text_after(n)`, `.int(i, default, minimum, maximum)`, `.flag(name)` |
| `ctx.respond(text)` | answer (edits your command message, later calls edit the same answer) |
| `ctx.reply(text)` | always a new reply message |
| `ctx.get_reply()` / `ctx.require_reply()` | the replied message (a RubX `Update`) |
| `ctx.resolve_user(value)` / `ctx.require_user()` | user guid from `u0…`, `@username` or the reply |
| `ctx.confirm(description, action)` | run `action` only after `.confirm` |
| `ctx.t(key, **values)` | translated string in the current language |
| `ctx.fmt` | formatter in the current theme (`section`, `block`, `kv`, `bullets`) |
| `ctx.client` | `UserbotClient`: `call()`, `send_text()`, `edit_text()`, `throttle()` |
| `ctx.api` | the RubX `Client` itself |
| `ctx.app` | the application: `repos`, `prefs`, `scheduler`, `tasks`, `cache`, `http`, `plugins` |
| `ctx.chat_guid`, `ctx.author_guid`, `ctx.message_id`, `ctx.chat_type`, `ctx.level`, `ctx.lang` | facts about the message |

Call RubX through `ctx.client.call(ctx.api.method, ...)`: it retries rate
limits with backoff, and network errors when you pass `idempotent=True`.

Raise `UserError(key, **values)` for expected failures (shown translated),
`UsageError` for bad arguments (shows the usage line). Other exceptions are
logged with an error id; RubX exceptions are mapped to friendly messages.

## Message handlers

```python
from userbot.core.command import on_message
from userbot.core.context import MessageEvent, StopPropagation


@on_message(priority=50, chat_types=["group"], include_own=False, include_commands=False)
async def watcher(event: MessageEvent) -> None:
    if "secret" in event.text:
        raise StopPropagation
```

Handlers run for every new message in priority order (lower first). The
moderation engine uses priority 10, filters 60, automation 70. Each handler
has a 30 second timeout and its failures are counted and logged without
affecting other handlers.

## Lifecycle hooks

```python
from userbot.core.plugin_manager import PluginHandle


async def setup(plugin: PluginHandle) -> None:
    config = await plugin.get_config()
    plugin.spawn(background_job(plugin), "poller")      cancelled automatically on unload
    plugin.app.scheduler.register("my_kind", handler)


async def teardown(plugin: PluginHandle) -> None:
    plugin.app.scheduler.unregister("my_kind")
```

Background tasks started with `plugin.spawn` are cancelled when the plugin is
unloaded, disabled or reloaded.

## Scheduled jobs

```python
await ctx.app.scheduler.add("my_kind", chat_guid, {"text": "hi"}, run_at=timestamp)
await ctx.app.scheduler.add("my_kind", chat_guid, payload, interval=3600)
await ctx.app.scheduler.add("my_kind", chat_guid, payload, daily_time="08:30")
```

Jobs are stored in the database, deduplicated, rescheduled before they run
and never replayed in bursts after downtime.

## Installing, updating, removing

1. Send the `.py` file to any chat (Saved Messages is convenient).
2. Reply to it with `.install`. The bot shows name, size, SHA-256 and the
   commands found, and nothing is imported yet.
3. Send `.confirm` to approve exactly that file. It is copied to
   `storage/plugins/`, recorded with its digest and loaded.

At start-up only approved files load, and a file whose content changed since
approval is refused. `.reload <name>` re-imports from disk (subject to the
same digest check), `.disable <name>` / `.enable <name>` persistently
unload/load, `.uninstall <name>` deletes the file and the approval.

## Trust boundary

A plugin runs in the same process with full access to your account. Review
the source before confirming. Built-in plugin names cannot be shadowed, file
size is limited to 250 KB, and the source must compile before it is staged.

## Testing a plugin

Use the fixtures in `tests/conftest.py`: `FakeRubX` refuses any method
`rubx.Client` lacks and checks every argument list against the real
signature, so a test that passes uses RubX correctly.
