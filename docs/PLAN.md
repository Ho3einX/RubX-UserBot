# RubX Userbot: implementation plan

This plan records the audit of RubX 1.0.0 (local clone, commit `a9e011b`) and
maps every requested command to the RubX API it uses. RubX is the only Rubika
client used. Nothing here reimplements RubX networking, crypto or auth.

## 1. RubX audit summary

Sources read: `README.md`, `docs/API_REFERENCE.md`, `docs/METHOD_MAP.md`,
`docs/ARCHITECTURE.md`, `examples/*.py`, and the package source under
`rubx/` (client, methods, types, handlers, filters, utils, rubino, enums,
exceptions).

Facts the userbot relies on:

| Area | RubX facility | Notes |
| --- | --- | --- |
| Client | `rubx.Client(name or Session, parse_mode=..., lang_code=..., platform=...)` | `name` is a `.rp` SQLite session or a `StringSession` |
| Login | `await client.start(phone_number, code_callback, password_callback)` | callbacks may be async; the userbot never logs the answers |
| Updates | `client.add_handler(func, handlers.MessageUpdates())`, `await client.listen()`, `await client.stop()` | `Update.action` is `New`/`Edit`/`Delete` |
| Update fields | `text`, `object_guid`, `author_guid`, `message_id`, `reply_message_id`, `is_me`, `is_group`, `is_channel`, `is_private`, `is_forward`, `is_event`, `event_data`, `file_inline`, `sticker`, `find_keys()` | attribute access searches the document |
| Shortcuts | `Update.reply`, `edit`, `delete`, `forward`, `copy`, `download`, `pin`, `unpin`, `get_reply_message` | |
| Errors | `rubx.exceptions`: `RubXError`, `RequestError`, `InvalidAuth`, `NotRegistered`, `TooRequests`, `InvalidInput`, `NetworkError`, `NoConnection`, `UploadError`, `StopHandler` | used for retries and messages |
| Text | `rubx.utils.bold/italic/underline/strike/spoiler/code/mention/hyperlink`, `is_rubika_link`, `get_rubika_links`, `is_group_link`, `is_channel_link`, `get_usernames`, `html_to_markdown` | |
| Enums | `rubx.enums.ReactionType`, `rubx.enums.Access` | |
| Rubino | `client.rubino()` returning `rubx.rubino.Rubino` | |

### RubX gaps and bugs found during the audit

1. `Client.join_chat(link)` sends every link without an `@` to `join_group`,
   so a channel invite link (`https://rubika.ir/joinc/...`) is routed to
   `joinGroup`. The userbot routes links itself with `utils.is_group_link` /
   `utils.is_channel_link` and calls `join_group` / `join_channel_by_link`.
2. There is no way to send plain text without Markdown parsing:
   `parse_mode=None` falls back to the client default and the client default
   cannot be `None`. The userbot wraps raw output (JSON, logs, code) in code
   blocks so Markdown cannot mangle it.
3. `Rubino.get_profile_posts` is sent as `getRecentFollowingPosts` (kept by
   RubX on purpose, see its ARCHITECTURE.md). `.rposts` uses it and documents
   that the server may answer with the following feed.
4. No per-member restriction (mute) API exists for user accounts. `.mute` is
   implemented as a soft mute: the userbot deletes new messages of the muted
   member (needs the `DeleteGlobalAllMessages` admin right). Documented as such.
5. No `send_location` / `send_contact` on the user `Client` (only on the Bot
   API client). `.location` and `.contact` are omitted.
6. No presence (set online) API. `.online` is redefined honestly (see matrix).
7. No account-age or verification signal, so `.antifake` is omitted.
8. `forward_messages` does not resolve `"me"` (unlike `send_message`), so the
   userbot passes the account guid explicitly for Saved Messages.
9. Without an image/video extra (Pillow, OpenCV or MoviePy), RubX's
   `_build_file_inline` falls back to type `File`, so photos and videos are
   delivered as documents. Documented in INSTALLATION and TROUBLESHOOTING.
10. `Client.download` buffers the whole file in memory (with an optional
    `save_as`); there is no streaming download API. Media commands therefore
    check the size against `max_upload_mb` before downloading.
11. Under this project's strict mypy settings RubX's own sources report a few
    typing errors (`rubx/filters`, `rubx/types/update.py`, `rubx/bot`); the
    userbot imports RubX with `follow_imports = "silent"`.

### Naming decisions

* `.quote` is the Messaging quote block; the Fun random quote is `.quotes`.
* `.tasks`, `.remind` and `.choose` appear in two categories of the brief and
  are implemented once (System, Automation and Utilities respectively).
* Extra commands needed by the design: `.confirm`, `.abort`, `.sudo`,
  `.install`, `.uninstall`, `.errors`, `.health`, `.autoformat`.

## 2. Architecture

```
main.py                         entry point
userbot/
  config/    settings.py defaults.py permissions.py
  core/      app.py client.py dispatcher.py command.py context.py args.py
             plugin_manager.py scheduler.py tasks.py database.py logger.py
             i18n.py confirm.py cache.py ratelimit.py http.py formatting.py
             backup.py terminal.py jalali.py safe_calc.py media_tools.py
  database/  models.py repo.py migrations/0001_initial.sql ...
  plugins/   system account messaging groups channels moderation automation
             media utilities fun rubino
  locales/   fa.json en.json
storage/     sessions downloads cache backups plugins   (git-ignored contents)
logs/        rotating log files                          (git-ignored)
tests/       pytest suite with a mocked RubX client
docs/        PLAN, INSTALLATION, COMMANDS, PLUGINS, CONFIGURATION, ARCHITECTURE,
             TROUBLESHOOTING, SECURITY
```

Key decisions:

* One `rubx.Client` per process; one `MessageUpdates` handler feeds the
  userbot dispatcher. RubX's own HTTP session is reused for every Rubika call.
* Commands are plain async functions decorated with `@command(...)`; the
  decorator only attaches metadata, the plugin manager collects it. This makes
  unload and reload exact.
* SQLite through the standard library on a single worker thread
  (`asyncio.to_thread`-style executor), numbered SQL migrations, explicit
  transactions, indexes.
* Owner-only by default. `SUDO` users can be granted; `PUBLIC` commands are
  few (`.report`, filters) and gated by per-group switches.
* Destructive commands go through a confirmation step (`.confirm`).
* Third-party plugins live in `storage/plugins/`, are never imported until the
  owner approves the exact SHA-256 with `.install` + `.confirm`, and are
  refused at start-up if the file changed.
* Automation is off until enabled, scoped per chat or chat type, rate limited
  globally and per chat, and never answers its own messages or channels.

## 3. Capability matrix

Status: **impl** = implemented with the listed RubX call; **local** = no
Rubika call needed (database or pure Python); **ext** = optional external
HTTP service, can be disabled; **omitted** = not shipped.

### System
| Command | RubX / mechanism | Status |
| --- | --- | --- |
| .help .commands .plugins .plugininfo .enable .disable .reload | registry / plugin manager | local |
| .restart .shutdown | `Client.stop()` then exit / re-exec | impl |
| .ping | `Client.get_time()` round trip | impl |
| .stats .status .uptime .version .info .performance .health .errors | runtime metrics, DB stats | local |
| .logs .debug | log file tail, log level | local |
| .config .setprefix .prefix .language .theme | DB prefs | local |
| .backup .restore .export .import .cleanup .cache | SQLite backup API, JSON export | local |
| .tasks .cancel | task manager + scheduler | local |
| .confirm .abort | confirmation manager | local |
| .sudo | DB permissions | local |
| .install .uninstall | plugin trust store | local |

### Account
| Command | RubX | Status |
| --- | --- | --- |
| .me .accountinfo | `get_me`, `get_two_passcode_status`, `get_privacy_setting` | impl |
| .profile | `get_user_info` / `get_info` | impl |
| .myid | `Client.guid` | impl |
| .username | `update_username`, `check_user_username` | impl |
| .name .bio | `update_profile` | impl |
| .avatar | `get_avatars`, `download_profile_picture` | impl |
| .setavatar | `Update.download`, `upload_avatar("me", ...)` | impl |
| .contacts | `get_contacts` | impl |
| .blocked .block .unblock | `get_blocked_users`, `block_user`, `unblock_user` | impl |
| .sessions | `get_my_sessions`, `terminate_session` (confirmed) | impl |
| .chatlist .dialogs | `get_chats` | impl |
| .online | `get_group_online_count` (online members of the current group) | impl, redefined: no presence API |
| .lastseen | `get_user_info` (last online) and `set_setting(show_my_last_online=...)` | impl |

### Messaging
| Command | RubX | Status |
| --- | --- | --- |
| .say .reply .markdown .html | `send_message(parse_mode=...)` | impl |
| .edit | `edit_message` | impl |
| .delete | `delete_messages` (confirmed when more than one) | impl |
| .forward .save | `forward_messages` | impl |
| .copy | `Update.copy` | impl |
| .pin .unpin | `set_pin_message` | impl |
| .react .unreact | `add_reaction`, `remove_reaction`, `enums.ReactionType` | impl |
| .bold .italic .code .spoiler .quote .link .mention | `rubx.utils` markup | impl |
| .id .msginfo | update fields, `get_messages_by_id` | impl |
| .history | `get_messages` | impl |
| .search | `search_chat_messages` | impl |
| .find | `search_global_objects` | impl |
| .translate | external translation service | ext |
| .count .charcount .wordcount | pure Python | local |
| .note .notes .clear | DB notes (clear confirmed) | local |
| .schedule | scheduler, then `send_message` | impl |

### Groups
| Command | RubX | Status |
| --- | --- | --- |
| .groupinfo | `get_group_info` | impl |
| .members .memberinfo | `get_group_all_members`, `get_user_info` | impl |
| .admins .adminlist | `get_group_admin_members`, `get_group_admin_access_list` | impl |
| .invitelink | `get_group_link` / `get_channel_link` | impl |
| .join | `join_group`, `join_channel_by_link`, `join_channel_action` | impl |
| .leave | `leave_chat` (confirmed) | impl |
| .creategroup | `add_group` (at most 5 explicit members) | impl |
| .renamegroup .setdescription .slowmode | `edit_group_info` | impl |
| .setphoto | `upload_avatar(group_guid, ...)` | impl |
| .setrules .rules .welcome .goodbye | DB + event messages | local + impl |
| .mute .unmute | soft mute: `delete_messages` on new messages | impl (soft) |
| .kick | `ban_group_member` then `unban_group_member` | impl |
| .ban .unban | `ban_group_member` | impl |
| .warn .unwarn .warnings .clearwarnings | DB, ban/soft-mute at limit | impl |
| .lock .unlock | per-type locks enforced with `delete_messages` | impl |
| .lockdown .unlockall | `get_group_default_access`, `set_group_default_access` | impl |
| .antispam .antiflood .antiforward .antilink .antibot | auto-mod toggles | impl |
| .antifake | none | omitted: no account-age signal |
| .filter .filters .addfilter .removefilter | keyword responses, `send_message` | impl |
| .purge .clean | `get_messages`, `delete_messages` (confirmed) | impl |
| .report .reports .audit | DB, notice to Saved Messages | local + impl |

### Channels
| Command | RubX | Status |
| --- | --- | --- |
| .channelinfo .channelstats | `get_channel_info` | impl (stats = counts the API returns) |
| .createchannel | `add_channel` | impl |
| .channeladmins | `get_channel_admin_members` | impl |
| .channelmembers | `get_channel_all_members` | impl |
| .channelinvite | `get_channel_link`, `set_channel_link` | impl |
| .channelpost .channelpostreply | `send_message` | impl |
| .channelhistory | `get_messages` | impl |
| .channelsearch | `search_chat_messages` | impl |
| .channelpin .channelunpin | `set_pin_message` | impl |
| .channelforward | `forward_messages` | impl |
| .channelsettings | `edit_channel_info` | impl |

### Automation
| Command | Mechanism | Status |
| --- | --- | --- |
| .autoreply .addreply .delreply .replies | rules + `send_message` | impl |
| .autotask .addtask .deltask | scheduler jobs | impl |
| .remind .reminders .cancelreminder | scheduler, message to Saved Messages | impl |
| .autosave | `forward_messages` to Saved Messages | impl |
| .autoforward | `forward_messages`, one target per rule, rate limited | impl |
| .autofilter | word filter deletion per chat | impl |
| .automations .automationinfo | DB | local |
| .tasks | shared with System `.tasks` | impl |

### Moderation
`.mod .modstatus .modconfig .addword .delword .words .addlinkrule
.dellinkrule .whitelist .blacklist .modlogs .warnlimit .setwarnlimit`: DB
configuration plus the auto-mod engine (`delete_messages`, `ban_group_member`,
`user_is_admin`). All impl.

### Media
| Command | RubX | Status |
| --- | --- | --- |
| .photo .video .audio .voice .document .upload | `send_photo`, `send_video`, `send_music`, `send_voice`, `send_document` (progress callback) | impl |
| .download | `Client.download(..., callback=...)` | impl |
| .fileinfo .mediainfo .gifinfo | `file_inline` fields | impl |
| .thumbnail | `file_inline.thumb_inline` then `send_photo` | impl |
| .sticker | `get_stickers_by_emoji`, `send_message(sticker=...)` | impl |
| .profilepic | `download_profile_picture` | impl |
| .compress .convert | Pillow (optional) / ffmpeg (optional) | impl, degrades |
| .extractaudio | ffmpeg (optional) | impl, degrades |

### Utilities
| Command | Mechanism | Status |
| --- | --- | --- |
| .time .date | zoneinfo, Jalali calendar | local |
| .weather | wttr.in | ext |
| .calc | AST evaluator, no `eval` | local |
| .random .choose .uuid .base64 .urlencode .urldecode .hash .json .password | stdlib | local |
| .qr | `qrcode` package (optional) then `send_photo` | impl, degrades |
| .timer .stopwatch | task manager | local |
| .remind | shared with Automation | impl |
| .poll | `create_poll` | impl |
| .ipinfo | ipinfo.io | ext |
| .useragent | `Client.user_agent`, `Client.platform` | impl |
| .location .contact | none for user accounts | omitted |

### Fun
`.joke .quote .fact .8ball .coin .dice .rps .reverse .emojify .mock .flip
.countdown .love .rate`: local. `.choose` is shared with Utilities.
`.countdown` edits one message, at most 10 steps.

### Rubino
| Command | RubX Rubino | Status |
| --- | --- | --- |
| .rubino .rpages | `get_profile_list` | impl |
| .rprofile | `get_my_profile_info` | impl |
| .rprofileinfo | `get_profile_info` | impl |
| .rposts | `get_profile_posts` (see gap 3) | impl |
| .rpost | `get_post_by_share_link` | impl |
| .rcomments | `get_comments` | impl |
| .rupload | `add_picture` / `add_video` (confirmed) | impl |

### Refused by policy
No commands for spam, mass messaging, mass invites (`add_group_members`,
`add_channel_members` are not exposed), Rubika abuse reports
(`report_object` is never called), account farming or limit evasion.

## 4. Phases

1. Audit and this plan.
2. Core: config, database and migrations, logger, dispatcher, command
   decorator, context, permissions, plugin manager, scheduler, client
   wrapper, graceful shutdown.
3. System, account and messaging plugins.
4. Groups, channels and moderation plugins.
5. Automation, media, utilities, fun and Rubino plugins.
6. Documentation and test hardening.

Every phase ends with `ruff`, `mypy` and `pytest` green and one commit.
Nothing can be verified against live Rubika servers without a logged-in
session; live tests are opt-in (`RUBX_USERBOT_LIVE_SESSION`).
