<p align="center">
  <img src="assets/banner.png" alt="RubX Self, a Rubika userbot built on RubX" width="100%">
</p>

# RubX Userbot

A modular, plugin-based **Rubika userbot** (self-bot) built on
[RubX](https://github.com/Ho3einX/RubX), the typed asynchronous Rubika
framework. It runs on your own account, answers only you by default, speaks
Persian (default) and English, and keeps everything it needs in one local
SQLite file.

![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![License](https://img.shields.io/badge/license-GPL--3.0--or--later-green)
![Typed](https://img.shields.io/badge/typing-mypy%20strict-informational)

> Built and tested against mocked RubX clients that validate every call
> against the real `rubx.Client` signatures. It has **not** been run against
> live Rubika servers yet; see [Verification status](#verification-status).

## Contents

- [Features](#features)
- [Requirements](#requirements)
- [Installation](#installation)
- [Authentication and first run](#authentication-and-first-run)
- [Using it](#using-it)
- [Command reference](#command-reference)
- [Configuration](#configuration)
- [Plugins](#plugins)
- [Database](#database)
- [Security](#security)
- [Troubleshooting](#troubleshooting)
- [Development](#development)
- [Verification status](#verification-status)
- [License and attribution](#license-and-attribution)

## Features

- **231 commands** in 11 plugins: system, account, messaging, groups,
  channels, moderation, automation, media, utilities, fun and Rubino
  ([full list](docs/COMMANDS.md)).
- **Command system**: several prefixes, aliases (also Persian ones such as
  `.راهنما`), quoted arguments (`"…"`, `«…»`), `--flags`, reply-based
  commands, categories, per-command enable/disable, permission overrides,
  cooldowns, execution statistics, global search and "did you mean"
  suggestions.
- **Plugins**: auto-discovered built-ins; third-party plugins installed from a
  `.py` file only after you review its SHA-256 and confirm; load, unload,
  reload and enable/disable without restarting; metadata, dependencies,
  per-plugin configuration, lifecycle hooks, message handlers and error
  isolation.
- **Group management**: info, members, admins and rights, invite links,
  settings, welcome/goodbye, warnings with escalation, kick/ban, soft mute,
  locks and lockdown, keyword filters, purge, internal reports and an audit log.
- **Automatic moderation** for groups you manage: flood and repeat detection,
  link rules, word filter, content locks, bot filter, white/black lists,
  admin bypass, per-group configuration and moderation logs.
- **Automation** (off until you switch it on): auto replies, chat-type
  scoped replies, auto save, auto forward, auto formatting, recurring tasks,
  reminders, all rate limited globally and per chat.
- **Media**: send from the downloads folder or URLs with progress, download,
  inspect, thumbnails, stickers, profile pictures, compress/convert with
  Pillow and ffmpeg when installed.
- **Reliability**: async everywhere, no blocking IO in the event loop, one
  RubX client and HTTP session, controlled retries for rate limits, bounded
  concurrency, tracked background tasks, graceful shutdown, durable scheduler
  that never runs a job twice.
- **Observability**: Rich console, rotating log files, secret redaction,
  error tracker with ids, `.stats`, `.performance`, `.health`, `.logs`.

## Requirements

- Python 3.10 or newer
- [RubX](https://github.com/Ho3einX/RubX) (installed from GitHub by
  `requirements.txt`) and its dependencies
- [Rich](https://github.com/Textualize/rich) for the terminal UI
- Optional: `Pillow` (photo previews, `.compress`, image `.convert`),
  `qrcode` (`.qr`), the `ffmpeg` executable (audio/video `.convert`,
  `.extractaudio`). RubX itself also uses Pillow to build photo thumbnails;
  without it RubX sends photos as documents.

## Installation

```bash
git clone https://github.com/Ho3einX/RubX-UserBot.git
cd RubX-UserBot
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install Pillow qrcode
```

More detail, including a systemd unit: [docs/INSTALLATION.md](docs/INSTALLATION.md).

## Authentication and first run

```bash
python main.py
```

The first run asks on the terminal for your phone number, the login code and
(if enabled) your two-step password. Codes and passwords are read without
echo and never logged. RubX stores the resulting session in
`storage/sessions/userbot.rp` (directory mode `700`, git-ignored).

To run without a session file, put a RubX `StringSession` string in the
environment instead:

```bash
export RUBX_USERBOT_SESSION_STRING="..."
python main.py
```

Start-up looks like this:

```
✓ plugin system
✓ plugin account
…
✓ connecting to Rubika
✓ session ready
╭──────────────── RubX Userbot v1.0.0 ────────────────╮
│ Account    u0…                                       │
│ Session    userbot                                   │
│ Prefixes   .                                         │
│ Language   fa                                        │
│ Plugins    11: account, automation, channels, …      │
│ Commands   231                                       │
╰──────────────────────────────────────────────────────╯
```

## Using it

Send commands from your own account in any chat. By default the answer
replaces your command message.

```
.help                  categories
.help groups           commands of a category
.help ping             details of one command
.help مدیریت           search
.ping                  🏓 Pong! 182 ms
.language en           switch to English
.setprefix ! .         use "!" and "." as prefixes
```

Destructive commands ask for confirmation:

```
.ban @spammer flooding
⚠️ Confirmation needed: Ban Spammer
To continue within 60s send: .confirm 3fa91c
.confirm
🚫 Spammer banned.
```

## Command reference

Every command, its arguments, permission and chat types:
**[docs/COMMANDS.md](docs/COMMANDS.md)** (generated from the code).
Commands RubX cannot support are listed there as not implemented
(`.location`, `.contact`, `.antifake`) instead of being faked.

## Configuration

Start-up settings come from environment variables (`RUBX_USERBOT_*`), an
optional `.env` file and an optional `config.json`; runtime preferences
(prefixes, language, theme, timeouts, automation limits, …) are changed with
`.config`. See [docs/CONFIGURATION.md](docs/CONFIGURATION.md).

## Plugins

Built-in plugins live in `userbot/plugins/`. A plugin is a module with
metadata and decorated functions:

```python
from userbot.core.command import command

PLUGIN_NAME = "hello_plugin"
PLUGIN_VERSION = "1.0.0"


@command("hello", aliases=["hi"], description="Say hello", description_fa="سلام")
async def hello(ctx):
    await ctx.respond("Hello!")
```

Install a third-party plugin by replying `.install` to its `.py` file and
confirming. Full guide: [docs/PLUGINS.md](docs/PLUGINS.md); a complete
example: [examples/hello_plugin.py](examples/hello_plugin.py).

## Database

One SQLite file, `storage/userbot.db`, accessed through a single worker
thread with numbered migrations (`userbot/database/migrations`), explicit
transactions and indexes. It stores preferences, command overrides and
statistics, plugin state and approvals, sudo users, notes, scheduled jobs,
automation rules and group moderation data. Message contents are not stored,
except notes and scheduled texts you create yourself.

`.backup`, `.restore`, `.export`, `.import` and `.cleanup` manage it; see
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#database).

## Security

Owner-only by default, explicit `.sudo` grants, public commands only where you
enable them, confirmation for destructive actions, a plugin trust boundary,
secret redaction, no Rubika abuse reports and no mass actions. Details:
[docs/SECURITY.md](docs/SECURITY.md).

## Troubleshooting

[docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) covers login problems,
rate limits, missing admin rights, media dependencies and more.

## Development

```bash
pip install -r requirements-dev.txt
ruff check . && ruff format --check .
mypy
pytest
python scripts/check_comments.py
python scripts/gen_commands.py
```

The suite (200+ tests) uses a fake RubX client that rejects any method
`rubx.Client` does not have and binds every call to the real signature.
Live tests are opt-in: `RUBX_USERBOT_LIVE_SESSION="<string session>" pytest tests/live -m live`.
They only read (profile, time, chat list).

The source has no `#` comments by convention; docstrings document the code.

## Verification status

Verified: every command, handler and core component against the mocked RubX
client, the SQLite layer, real ffmpeg and Pillow conversions, and the HTTP
helper against a local server.

Not verified live (needs a logged-in Rubika session): the exact field names
Rubika returns for some calls (member lists, sessions, event messages used by
welcome/goodbye, Rubino responses), admin-right detection for group creators,
and the behaviour of `get_messages` paging used by `.purge`/`.clean`. These
paths are written defensively and degrade to "not found" messages rather than
crashing.

## License and attribution

Released under the GNU General Public License v3.0 or later (see
[LICENSE](LICENSE)), matching RubX. RubX is a derivative of Rubpy by Shayan
Heidari and contributors. This project is not affiliated with or endorsed by
Rubika.
