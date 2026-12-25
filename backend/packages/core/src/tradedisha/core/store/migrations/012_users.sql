-- The people who may sign in (spec §10.6), used only while `sign_in` is on.
CREATE TABLE users (
    id           INTEGER PRIMARY KEY,
    name         TEXT    NOT NULL,
    secret       TEXT    NOT NULL,            -- the authenticator key, base32; '' once removed
    created_ts   INTEGER NOT NULL,            -- epoch ms
    last_used_ts INTEGER,                     -- the last sign-in
    last_step    INTEGER NOT NULL DEFAULT 0,  -- the 30-second step of the last code taken
    removed_ts   INTEGER                      -- a removed user's row stays: acceptances name it
);
CREATE UNIQUE INDEX users_name ON users (name COLLATE NOCASE) WHERE removed_ts IS NULL;

-- Each key already taken from the settings, by hash, so a user removed since stays removed.
CREATE TABLE users_seeded (
    fingerprint TEXT    PRIMARY KEY,
    seeded_ts   INTEGER NOT NULL
);

-- The browsers signed in, by the hash of their cookie.
CREATE TABLE user_sessions (
    token_hash TEXT    PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users (id),
    created_ts INTEGER NOT NULL,
    expires_ts INTEGER NOT NULL
);

-- Whose acceptance it is; NULL where nobody signs in.
ALTER TABLE disclaimer_acceptances ADD COLUMN user_id INTEGER REFERENCES users (id);
