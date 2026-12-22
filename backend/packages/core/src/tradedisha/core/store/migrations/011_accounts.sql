-- Registered users, by invitation (enhancement 94, spec §14.6). Used only where
-- TRADEDISHA_ACCOUNTS is on; elsewhere everything is user 1's, the owner.
CREATE TABLE IF NOT EXISTS users (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,  -- never reused
    name           TEXT    NOT NULL,
    phone          TEXT,              -- +919812345678; the sign-in name, never messaged
    role           TEXT    NOT NULL CHECK (role IN ('viewer', 'trader', 'admin')),
    created_at     INTEGER NOT NULL,  -- epoch ms, as every time here
    registered_at  INTEGER,           -- the first phone was paired; NULL: only invited
    last_signed_in INTEGER,
    removed_at     INTEGER            -- the row stays, for what they accepted and did
);
CREATE UNIQUE INDEX IF NOT EXISTS users_phone ON users (phone) WHERE removed_at IS NULL;
INSERT OR IGNORE INTO users (id, name, role, created_at) VALUES (1, 'Owner', 'admin', 0);

-- A person's authenticator keys, one per phone; each works until it is removed.
CREATE TABLE IF NOT EXISTS user_keys (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id      INTEGER NOT NULL REFERENCES users (id),
    secret       TEXT    NOT NULL,  -- base32
    created_at   INTEGER NOT NULL,
    last_used_at INTEGER,
    last_step    INTEGER NOT NULL DEFAULT 0  -- the 30 s step of the last code taken: no reuse
);

-- One-time links: to register, or to add a phone. A new one replaces the person's last.
CREATE TABLE IF NOT EXISTS invites (
    user_id    INTEGER PRIMARY KEY REFERENCES users (id),
    token_hash TEXT    NOT NULL UNIQUE,  -- SHA-256: the link itself is not stored
    created_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL,
    secret     TEXT                      -- the key being paired, once the terms are accepted
);

-- Signed-in browsers.
CREATE TABLE IF NOT EXISTS user_sessions (
    token_hash TEXT    PRIMARY KEY,      -- SHA-256 of the cookie
    user_id    INTEGER NOT NULL REFERENCES users (id),
    key_id     INTEGER NOT NULL,         -- the phone it was opened with
    created_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL
) WITHOUT ROWID;

-- Every version of the disclaimer and terms, as shown, and who accepted which.
CREATE TABLE IF NOT EXISTS terms_versions (
    version TEXT    PRIMARY KEY,
    dated   TEXT    NOT NULL,
    text    TEXT    NOT NULL,
    seen_at INTEGER NOT NULL
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS terms_accepted (
    user_id     INTEGER NOT NULL REFERENCES users (id),
    version     TEXT    NOT NULL REFERENCES terms_versions (version),
    accepted_at INTEGER NOT NULL,
    PRIMARY KEY (user_id, version)
) WITHOUT ROWID;

-- The consents the owner says they hold to show exchange data to others. The newest row not
-- withdrawn is in force; with none, only the owner may use a live or recorded feed.
CREATE TABLE IF NOT EXISTS sharing_consent (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    market_by    TEXT    NOT NULL,  -- the market data: who gave it, the day (ISO), a reference
    market_on    TEXT    NOT NULL,
    market_ref   TEXT    NOT NULL,
    sebi_by      TEXT    NOT NULL,  -- SEBI's rules: the same
    sebi_on      TEXT    NOT NULL,
    sebi_ref     TEXT    NOT NULL,
    recorded_at  INTEGER NOT NULL,
    withdrawn_at INTEGER
);
