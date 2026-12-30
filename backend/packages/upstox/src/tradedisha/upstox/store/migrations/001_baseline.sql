-- Upstox's table as the legacy chain (001-018) left it (spec §8.1). A database made before
-- E77.7a already has it, so on it this file changes nothing.

-- The daily access token; the latest row is in force. Local and gitignored, never logged.
CREATE TABLE IF NOT EXISTS sessions (
    id          INTEGER PRIMARY KEY,
    token       TEXT NOT NULL,
    obtained_at INTEGER NOT NULL,
    expires_at  INTEGER NOT NULL
);
