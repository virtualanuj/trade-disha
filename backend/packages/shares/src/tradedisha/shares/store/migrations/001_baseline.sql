-- The shares market's tables (spec §32.4).

-- The raw feed of every share on the list, the replay source. `depth` is the book's five
-- levels, packed (core:store/ticks.py); the best bid and ask are its first. The feed repeats
-- the previous close and the day's candle on every tick, so each is written only when it
-- changes for a key: NULL means "as before".
CREATE TABLE IF NOT EXISTS share_ticks (
    key        TEXT    NOT NULL,
    ts         INTEGER NOT NULL,
    ltp        REAL    NOT NULL,
    volume     INTEGER,   -- the day's, so far
    ltq        INTEGER,   -- last traded quantity
    atp        REAL,      -- exchange average traded price
    tbq        INTEGER,   -- total buy quantity pending
    tsq        INTEGER,   -- total sell quantity pending
    depth      BLOB,
    close_prev REAL,
    day_open   REAL,
    day_high   REAL,
    day_low    REAL
);
CREATE INDEX IF NOT EXISTS ix_share_ticks_key_ts ON share_ticks (key, ts);
CREATE INDEX IF NOT EXISTS ix_share_ticks_ts ON share_ticks (ts);

-- The shares the trader added to the list, beside the F&O stocks, which are always on it.
CREATE TABLE IF NOT EXISTS share_picks (
    key      TEXT    PRIMARY KEY,   -- NSE_EQ|<ISIN>
    symbol   TEXT    NOT NULL,
    added_ts INTEGER NOT NULL       -- epoch ms
);
