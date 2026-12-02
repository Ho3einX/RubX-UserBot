CREATE TABLE prefs (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE app_state (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE command_config (
    name TEXT PRIMARY KEY,
    enabled INTEGER NOT NULL DEFAULT 1,
    permission INTEGER,
    cooldown REAL,
    updated_at REAL NOT NULL
);

CREATE TABLE command_stats (
    name TEXT PRIMARY KEY,
    calls INTEGER NOT NULL DEFAULT 0,
    errors INTEGER NOT NULL DEFAULT 0,
    total_ms REAL NOT NULL DEFAULT 0,
    last_used REAL
);

CREATE TABLE plugin_config (
    name TEXT PRIMARY KEY,
    enabled INTEGER NOT NULL DEFAULT 1,
    config TEXT NOT NULL DEFAULT '{}',
    updated_at REAL NOT NULL
);

CREATE TABLE trusted_plugins (
    name TEXT PRIMARY KEY,
    sha256 TEXT NOT NULL,
    file_name TEXT NOT NULL,
    approved_at REAL NOT NULL
);

CREATE TABLE sudo_users (
    user_guid TEXT PRIMARY KEY,
    level INTEGER NOT NULL,
    added_at REAL NOT NULL
);

CREATE TABLE notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    content TEXT NOT NULL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    chat_guid TEXT NOT NULL,
    payload TEXT NOT NULL DEFAULT '{}',
    next_run REAL NOT NULL,
    interval REAL,
    daily_time TEXT,
    enabled INTEGER NOT NULL DEFAULT 1,
    dedupe_key TEXT NOT NULL,
    run_count INTEGER NOT NULL DEFAULT 0,
    fail_count INTEGER NOT NULL DEFAULT 0,
    last_run REAL,
    last_error TEXT,
    created_at REAL NOT NULL
);

CREATE INDEX idx_jobs_due ON jobs (enabled, next_run);
CREATE INDEX idx_jobs_kind ON jobs (kind, enabled);
CREATE UNIQUE INDEX idx_jobs_dedupe ON jobs (dedupe_key) WHERE enabled = 1;

CREATE TABLE automation_rules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    scope TEXT NOT NULL,
    chat_guid TEXT,
    trigger TEXT NOT NULL DEFAULT '',
    match_type TEXT NOT NULL DEFAULT 'contains',
    response TEXT NOT NULL DEFAULT '',
    target_guid TEXT,
    enabled INTEGER NOT NULL DEFAULT 1,
    cooldown REAL NOT NULL DEFAULT 60,
    hits INTEGER NOT NULL DEFAULT 0,
    last_hit REAL,
    created_at REAL NOT NULL
);

CREATE INDEX idx_rules_kind ON automation_rules (kind, enabled);
CREATE INDEX idx_rules_chat ON automation_rules (chat_guid);
CREATE UNIQUE INDEX idx_rules_unique ON automation_rules (kind, scope, COALESCE(chat_guid, ''), trigger, match_type);

CREATE TABLE group_settings (
    chat_guid TEXT PRIMARY KEY,
    settings TEXT NOT NULL DEFAULT '{}',
    updated_at REAL NOT NULL
);

CREATE TABLE mod_words (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_guid TEXT NOT NULL,
    word TEXT NOT NULL,
    created_at REAL NOT NULL,
    UNIQUE (chat_guid, word)
);

CREATE TABLE link_rules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_guid TEXT NOT NULL,
    pattern TEXT NOT NULL,
    action TEXT NOT NULL,
    created_at REAL NOT NULL,
    UNIQUE (chat_guid, pattern)
);

CREATE TABLE user_lists (
    chat_guid TEXT NOT NULL,
    user_guid TEXT NOT NULL,
    list TEXT NOT NULL,
    expires_at REAL,
    created_at REAL NOT NULL,
    PRIMARY KEY (chat_guid, user_guid, list)
);

CREATE INDEX idx_user_lists_list ON user_lists (chat_guid, list);

CREATE TABLE warnings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_guid TEXT NOT NULL,
    user_guid TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    actor_guid TEXT,
    created_at REAL NOT NULL
);

CREATE INDEX idx_warnings_user ON warnings (chat_guid, user_guid);

CREATE TABLE mod_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_guid TEXT NOT NULL,
    action TEXT NOT NULL,
    target_guid TEXT,
    reason TEXT NOT NULL DEFAULT '',
    actor TEXT NOT NULL,
    created_at REAL NOT NULL
);

CREATE INDEX idx_mod_logs_chat ON mod_logs (chat_guid, created_at);

CREATE TABLE reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_guid TEXT NOT NULL,
    reporter_guid TEXT NOT NULL,
    target_guid TEXT,
    message_id TEXT,
    reason TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'open',
    created_at REAL NOT NULL
);

CREATE INDEX idx_reports_chat ON reports (chat_guid, status);
