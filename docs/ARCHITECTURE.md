# Architecture

## Overview

```
                ┌──────────────── rubx.Client (one per process) ────────────────┐
 Rubika  ◀────▶ │ WebSocket listen()  ·  HTTP session  ·  crypto/auth  ·  media  │
                └───────────────┬────────────────────────────────▲───────────────┘
                                │ MessageUpdates                 │ every API call
                                ▼                                │
 ┌───────────────────── Dispatcher (bounded concurrency) ─────┐  │
 │ new messages only · own-echo filter · prefix + name parse  │  │
 │ permission → overrides → chat/reply/args → cooldown        │  │
 │ Context ── command func (timeout, error mapping, stats)    │──┤ UserbotClient
 │ EventBus ── plugin handlers by priority (isolated)         │──┤  retries · throttle
 └─────────────────────────────────────────────────────────────┘  │  echo marks · redaction
        │                 │                │                      │
   PluginManager      Scheduler        TaskManager ───────────────┘
   (registry,        (jobs table,      (tracked tasks,
    trust store)      handlers)         cancellation)
        │                 │
        └──────── Database (SQLite on one worker thread, migrations) ──── Repositories
```

`userbot/core/app.py` wires everything into one `Application`.

## Components

| Module | Responsibility |
| --- | --- |
| `config/settings.py` | Immutable start-up settings from env, `.env`, `config.json` |
| `config/defaults.py` | Runtime preference specs and validation |
| `config/permissions.py` | `Level`: PUBLIC < SUDO < OWNER |
| `core/client.py` | Wrapper around `rubx.Client`: retries, outgoing throttle, own-echo recognition, secret registration |
| `core/dispatcher.py` | Update routing, checks, command execution, message handlers, metrics |
| `core/command.py` | `@command`, `@on_message`, `CommandRegistry` (names, aliases, search, suggestions) |
| `core/context.py` | `Context` for commands, `MessageEvent` for handlers, `UserError`, `StopPropagation` |
| `core/args.py` | Prefix splitting and argument parsing (quotes, `«»`, flags, Persian digits) |
| `core/plugin_manager.py` | Discovery, validation, load/unload/reload, dependencies, trust store, lifecycle hooks |
| `core/scheduler.py` | Durable job scheduler (one-off, interval, daily) |
| `core/tasks.py` | Tracked background tasks with owners |
| `core/database.py` | Async SQLite wrapper, transactions, migrations, backup API |
| `database/repo.py` | All application SQL, typed records from `database/models.py` |
| `core/preferences.py` | Runtime preferences and permission levels of authors |
| `core/logger.py` | Console and rotating file logging, redaction, error tracker |
| `core/i18n.py` | Persian/English strings with fallback |
| `core/confirm.py` | One pending confirmation per user and chat |
| `core/modtools.py` | Shared moderation actions (delete, ban, kick, soft mute, warnings) |
| `core/helpers.py` | Admin rights, names, files, media download |
| `core/http.py` | Optional external HTTP services (separate from Rubika traffic) |
| `core/media_tools.py` | Optional Pillow and ffmpeg processing off the event loop |
| `core/backup.py` | Backups, restore, JSON export and import |

## Update flow

1. RubX decrypts a WebSocket document and calls `Dispatcher.handle_update`
   for each message update. A semaphore bounds concurrent processing.
2. Only `New` messages are processed. Own messages the bot itself just sent or
   edited are recognised (by chat + message id, or chat + rendered text) and
   skipped, so the bot can never execute its own output.
3. A text that starts with a prefix followed by a word is looked up in the
   registry. Unknown names get "did you mean" suggestions for the owner only.
4. Permission: the owner is the account itself (`Update.is_me`); sudo users
   come from the database; everyone else is public. Commands above the
   author's level are silently ignored.
5. Overrides, chat type, reply and argument checks, then cooldowns (never for
   the owner).
6. The command runs with a timeout. Exceptions are mapped: `UserError` and
   `UsageError` to friendly text, RubX's `TooRequests`, `InvalidAuth`,
   `InvalidInput`, `RequestError`, `NetworkError` to translated messages, and
   anything else to "internal error #id" with the traceback in the log.
7. Message handlers of plugins run in priority order; a handler may stop
   propagation (the moderation engine does after deleting a message).

## Answers

`Context.respond` edits the owner's command message (configurable) and keeps
editing the same message for progress updates; otherwise it replies. All
outgoing text passes the secret redactor and is truncated below Rubika's
limit. RubX always parses Markdown, so raw output (JSON, logs) is wrapped in
code blocks.

## Database

SQLite file `storage/userbot.db`, WAL mode, foreign keys on. All statements run
on one dedicated thread, serialised by a lock; `transaction()` groups
statements atomically and nests. Migrations are numbered SQL files applied in
order and recorded in `schema_migrations`.

| Table | Contents |
| --- | --- |
| `prefs`, `app_state` | runtime preferences, small state (last start, restart marker) |
| `command_config`, `command_stats` | per-command overrides and usage statistics |
| `plugin_config`, `trusted_plugins` | plugin enable flags and settings, approved third-party digests |
| `sudo_users` | granted accounts |
| `notes` | named notes |
| `jobs` | scheduled messages, reminders, automation tasks (unique partial index prevents duplicates) |
| `automation_rules` | replies, filters, auto save, auto forward |
| `group_settings` | per-group moderation, greetings, rules, locks (JSON, tolerant parsing) |
| `mod_words`, `link_rules`, `user_lists`, `warnings`, `mod_logs`, `reports` | moderation data |

Backups use SQLite's online backup API and are integrity-checked before a
restore; a safety backup is written first. Exports contain configuration and
user data but not statistics, logs or plugin approvals; imports are validated
(format, version, known tables and columns, size) and atomic.

## Scheduler guarantees

* Due jobs are moved to their next run *before* they execute.
* Recurring jobs skip missed slots instead of firing in bursts.
* One-off jobs missed by more than six hours are cancelled, not sent late.
* A recurring job is disabled after five consecutive failures.
* Duplicates (same kind, chat, payload and schedule) are refused.

## Concurrency and shutdown

Everything is `asyncio`. Blocking work (SQLite, files, Pillow) runs in worker
threads; ffmpeg runs as a subprocess with a timeout. Background tasks are
tracked by owner and cancelled when their plugin unloads. Shutdown order:
scheduler, plugins (teardown hooks), tasks, external HTTP session, RubX client,
database. `.restart` stores a marker, stops listening and re-executes the
process; the system plugin announces completion in the original chat.

## RubX usage

Only public RubX APIs are used (see `docs/PLAN.md` for the full map). The test
suite enforces this: the fake client refuses methods `rubx.Client` (or
`rubx.rubino.Rubino`) does not define and binds every call to the real
signature.
