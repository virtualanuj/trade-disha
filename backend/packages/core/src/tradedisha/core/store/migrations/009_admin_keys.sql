-- The authenticator keys that open Admin (enhancement 93, spec §14.5), one per phone. No rows:
-- Admin is not locked. A key works until its row is deleted, whatever keys are added after it.
CREATE TABLE IF NOT EXISTS admin_keys (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,  -- never reused: sessions are tied to it
    name         TEXT    NOT NULL UNIQUE COLLATE NOCASE,  -- "My phone"
    secret       TEXT    NOT NULL,  -- base32, as the authenticator app holds it
    created_at   INTEGER NOT NULL,  -- epoch ms
    last_used_at INTEGER,           -- epoch ms
    last_step    INTEGER NOT NULL DEFAULT 0  -- the 30 s step of the last code taken: no reuse
);
