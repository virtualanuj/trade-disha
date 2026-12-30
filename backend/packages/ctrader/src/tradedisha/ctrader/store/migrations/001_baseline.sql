-- cTrader's table as the legacy chain (001-018) left it (spec §8.1). A database made before
-- E77.7a already has it, so on it this file changes nothing.

-- cTrader's credentials for spot gold and silver, entered in the app (Tools -> cTrader;
-- spec §14.1). Each save, refresh or forget is a new row holding the whole set; the latest
-- is in force. A blank client id or secret falls back to .env. Never logged and never sent
-- to the page; this file is local and gitignored, like the Upstox token.
CREATE TABLE IF NOT EXISTS ctrader_credentials (
    id            INTEGER PRIMARY KEY,
    client_id     TEXT NOT NULL DEFAULT '',
    client_secret TEXT NOT NULL DEFAULT '',
    access_token  TEXT NOT NULL DEFAULT '',
    refresh_token TEXT NOT NULL DEFAULT '',
    expires_at    INTEGER,          -- epoch ms; NULL without an access token
    saved_at      INTEGER NOT NULL,
    source        TEXT NOT NULL     -- saved, refreshed or forgotten
);
