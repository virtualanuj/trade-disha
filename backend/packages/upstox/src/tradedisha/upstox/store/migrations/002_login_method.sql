-- How the app logs in to Upstox (enhancement 85, spec §14.4): the daily login (`sessions`)
-- or the Analytics Token saved here. One row, changed in place, so a forgotten token is
-- gone. No row until the first save, which reads as the Analytics Token with none saved
-- (`upstox:auth.py:DEFAULT_METHOD`; every save writes the method, so the column's own
-- default is never used). Never logged, never sent to the page.
CREATE TABLE upstox_login (
    id         INTEGER PRIMARY KEY CHECK (id = 1),
    method     TEXT NOT NULL DEFAULT 'daily',  -- daily or analytics
    token      TEXT NOT NULL DEFAULT '',       -- the Analytics Token; blank: none saved
    saved_at   INTEGER,                        -- epoch ms; NULL without a token
    expires_at INTEGER,                        -- a year after the save
    refused    INTEGER NOT NULL DEFAULT 0      -- 1 once Upstox refused the token
);
