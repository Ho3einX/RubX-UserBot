# Security

## Who can run commands

* **Owner**: messages sent by the logged-in account itself. Every command is
  owner-only unless it says otherwise.
* **Sudo**: accounts you grant with `.sudo add <user>`. Sudo users can run
  commands marked `sudo` (help, ids, a few harmless utilities and games) and
  never owner commands. Sudo can never be raised to owner.
* **Public**: only `.rules` and `.report`, and only in groups where you turned
  the feature on. Public and sudo use is throttled by `public_cooldown` and
  per-command cooldowns.

Commands above the author's level are ignored without any answer, so strangers
cannot even probe which commands exist. Overrides (`command_config`) can raise
or lower a command's level.

## Destructive actions

Ban, kick, purge, clean, leave, lockdown, link renewal, session termination,
restore, import, cleanup, note clearing, plugin install/uninstall and Rubino
publishing ask for `.confirm` from the same user in the same chat within
`confirm_timeout` seconds (default 60). Only one action can be pending per
user and chat. The owner may add `--yes` to skip the question deliberately.

Admin actions first check that the account is an admin of the group with the
specific right (`BanMember`, `DeleteGlobalAllMessages`, `PinMessages`,
`ChangeInfo`, `SetJoinLink`, `SetMemberAccess`). Admins can never be warned,
muted, kicked or banned by the bot.

## Secrets

* Login codes and passwords are read with `getpass` and never logged.
* Session files live in `storage/sessions` (mode `700`, git-ignored). A string
  session is only read from the environment or `.env`.
* After login the RubX auth key and private key are registered with the
  redactor. Every log record, every error message and every command answer
  passes through it (text you send deliberately with `.say` is sent as typed); PEM private keys and `auth`, `password`, `token`,
  `session`, `phone_code` style fields are masked as well.
* `.me`, `.contacts` and `.accountinfo` do not display phone numbers.

## Third-party plugins

Plugins run with full access to the account. The trust boundary:

1. A file is staged for review, never imported.
2. You approve the exact SHA-256 with `.confirm`.
3. Start-up loads only approved files and refuses a file whose digest changed.
4. Built-in plugin names cannot be shadowed; size is capped; the source must
   compile.

## Files

Media commands read local files only from `storage/downloads` (path traversal
is rejected) and refuse files above `max_upload_mb`. Downloaded names are
sanitised. URLs must be `http(s)`.

## Platform rules and abuse

The userbot deliberately has no features for spam, mass messaging, mass
invitations, account farming, reporting abuse or limit evasion:

* `add_group_members`, `add_channel_members` and `report_object` are never
  called. `.creategroup` accepts at most five explicitly listed members.
* `.report` is an internal report to *you* (Saved Messages), not a Rubika
  abuse report.
* Automation is off by default, scoped to one chat or to private chats, never
  answers bots, itself or channels, has per-rule cooldowns (at least 300 s for
  catch-all replies) and hourly caps overall and per chat. Recurring tasks are
  limited to ten and run at most every fifteen minutes.
* Everything the bot sends goes through an outgoing rate limiter, and Rubika
  rate-limit errors are respected with backoff rather than retried
  aggressively.

## Backups

Backups and exports stay in `storage/backups` unless you pass `--send`, which
uploads them to your own Saved Messages. Exports exclude plugin approvals so an
import can never grant trust to code.

## Reporting a vulnerability

Open a private security advisory on the GitHub repository.
