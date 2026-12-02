# Troubleshooting

## The bot does not answer my commands

* Check the prefix: `.prefix` (from your account) or look at `RUBX_USERBOT_PREFIXES`.
  A space after the prefix (`. ping`) is not a command.
* The command may be disabled: `.help <name>` shows "Enabled", `.enable <name>`.
* Its plugin may be disabled or failed to load: `.plugins`.
* Commands sent by other accounts are ignored unless they are sudo or public.
* Look at `.errors` and `.logs`.

## Login problems

* The first run must be interactive (it asks for phone, code and password).
* "The Rubika session is no longer valid": the session was terminated from
  another device. Delete `storage/sessions/<name>.rp` (or the string session)
  and log in again.
* Behind a proxy: set `RUBX_USERBOT_PROXY`.

## "Rubika is rate limiting"

RubX raised `TooRequests`. The client already retried with backoff. Wait and
slow down; automation limits (`.config automation_hourly_limit`) and the
outgoing throttle exist to avoid this.

## "Your account is not an admin" / "lacks the required right"

Group actions check the account's admin rights (cached for a minute). Give the
account the named right in Rubika, then wait a minute or run `.cache clear`.

## Moderation does nothing

* `.mod on` must be enabled for that group (`.modstatus`).
* Admins and whitelisted members are never moderated.
* The account needs `DeleteGlobalAllMessages`.

## Automation does nothing

* The master switch is off by default: `.autoreply on`.
* Rules are scoped (`here` or `private`); check `.automations`.
* Hourly caps may be reached; see the limits in `.automations`.

## Media

* "needs Pillow/ffmpeg/qrcode": install the extra (see INSTALLATION.md).
* Photos arrive as documents: install Pillow; RubX needs it to build the photo
  thumbnail and otherwise sends the file as a document.
* "Only files inside the downloads folder": put the file in `storage/downloads`
  or use an `https://` URL.
* "File is larger than the limit": raise `.config max_upload_mb`.

## External services

`.weather`, `.translate` and `.ipinfo` call third-party services (wttr.in,
MyMemory, ipinfo.io). They fail when `external_services` is off, the service
is down, or the network blocks it.

## Scheduled messages and reminders

* `.tasks` lists them; times use `.config timezone`.
* One-off jobs missed by more than six hours while the bot was offline are
  cancelled instead of being sent late.
* Times like `21:30` mean the next occurrence; dates must be in the future.

## Database

* Take a `.backup` before experiments; `.restore` lists backups.
* A broken third-party plugin cannot corrupt the schema, but it can write data;
  `.uninstall` it and restore if needed.

## Collecting details for a bug report

`.version`, `.health`, `.errors`, and the relevant lines of `logs/userbot.log`
(secrets are redacted automatically).
