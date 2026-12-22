-- Admin's lock can be switched off with its keys kept (enhancement 93, spec §14.5). No row: on,
-- which locks once there is a key.
CREATE TABLE IF NOT EXISTS admin_switch (
    id         INTEGER PRIMARY KEY CHECK (id = 1),
    lock_on    INTEGER NOT NULL,  -- 0 or 1
    changed_at INTEGER NOT NULL   -- epoch ms
);

-- The keys taken from TRADEDISHA_ADMIN_KEYS, by the SHA-256 of the key, so that one the admin
-- removed does not come back at the next start.
CREATE TABLE IF NOT EXISTS admin_keys_seeded (
    fingerprint TEXT    PRIMARY KEY,
    seeded_at   INTEGER NOT NULL  -- epoch ms
) WITHOUT ROWID;
