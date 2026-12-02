# Configuration

There are two layers.

## Start-up settings

Read once at start-up. Precedence: process environment, then `.env`, then
`config.json`, then defaults. Secrets (`SESSION_STRING`) are only read from
the environment or `.env`, never from `config.json`.

| Environment variable | `config.json` key | Default | Meaning |
| --- | --- | --- | --- |
| `RUBX_USERBOT_HOME` | - | current directory | Project root holding `storage/` and `logs/` |
| `RUBX_USERBOT_SESSION` | `session_name` | `userbot` | Session file name in `storage/sessions` |
| `RUBX_USERBOT_SESSION_STRING` | - | - | RubX `StringSession`; replaces the session file |
| `RUBX_USERBOT_PHONE` | `phone_number` | - | Phone number offered to the login |
| `RUBX_USERBOT_LANG` | `language` | `fa` | Initial language (`fa` or `en`) |
| `RUBX_USERBOT_PREFIXES` | `prefixes` | `.` | Initial prefixes, comma or space separated |
| `RUBX_USERBOT_LOG_LEVEL` | `log_level` | `INFO` | Log level |
| `RUBX_USERBOT_PLATFORM` | `platform` | `PWA` | RubX platform emulation: `PWA` or `Android` |
| `RUBX_USERBOT_PROXY` | `proxy` | - | Proxy URL passed to RubX |
| `RUBX_USERBOT_EXTERNAL` | `external_services` | `1` | Allow optional external HTTP services at all |
| `RUBX_USERBOT_MAX_CONCURRENCY` | `max_concurrency` | `32` | Updates processed at once (1-256) |
| `RUBX_USERBOT_HTTP_TIMEOUT` | `http_timeout` | `15` | Seconds for external services |

Templates: [`.env.example`](../.env.example) and
[`config.example.json`](../config.example.json). Invalid values stop the
start-up with a clear error.

## Runtime preferences

Stored in the database and changed from chat with `.config`:

```
.config                         list everything
.config command_timeout         show one value with its allowed range
.config command_timeout 60      change it (validated)
.config reset command_timeout   back to the default
```

| Key | Default | Allowed | Meaning |
| --- | --- | --- | --- |
| `prefixes` | `["."]` | 1-5 prefixes of 1-3 symbols | Also `.setprefix` |
| `language` | `fa` | `fa`, `en` | Also `.language` |
| `theme` | `boxed` | `boxed`, `minimal`, `plain` | Output style, also `.theme` |
| `edit_responses` | `true` | on/off | Answer by editing your command message |
| `command_timeout` | `120` | 5-3600 | Seconds before a command is cancelled |
| `timezone` | `Asia/Tehran` | any IANA zone | Used by `.time`, `.date`, schedules and listings |
| `confirm_timeout` | `60` | 10-600 | Seconds a `.confirm` stays valid |
| `external_services` | `true` | on/off | Weather, translation and IP lookups |
| `automation_enabled` | `false` | on/off | Master switch of automation (also `.autoreply on`) |
| `automation_hourly_limit` | `30` | 1-300 | Automatic messages per hour, overall |
| `automation_chat_limit` | `5` | 1-60 | Automatic messages per hour per chat |
| `max_jobs` | `100` | 1-1000 | Active scheduled jobs |
| `max_upload_mb` | `50` | 1-2000 | Largest file media commands download or send |
| `public_cooldown` | `5` | 0-3600 | Seconds between public/sudo commands per user |

## Per-command settings

```
.disable ping --command     disable a command
.enable ping                enable it again
.disable fun                disable a whole plugin (persists across restarts)
```

Per-command permission and cooldown overrides are stored in the
`command_config` table (they survive `.export`/`.import`).

## Per-group settings

Moderation, greetings, rules, filters and reports are configured per group
with the commands of the Groups and Moderation plugins (`.mod`, `.modconfig`,
`.welcome`, `.lock`, …) and shown with `.modstatus`.

## Plugin configuration

Plugins declare defaults in `PLUGIN_CONFIG`; values are stored in
`plugin_config` and read with `PluginHandle.get_config()`. The automation
plugin uses it for `autoformat`.
