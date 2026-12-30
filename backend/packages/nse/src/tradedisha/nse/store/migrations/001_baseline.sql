-- NSE's tables as the legacy chain (001-018) left them (spec §8.1). A database made before
-- E77.7a already has every one, so on it this file changes nothing.

-- The raw NSE feed (indices, futures, options), the replay source. close_prev: the previous
-- close, so a replayed day can show the change on the day; written only when it changes for
-- a key, so almost every row leaves it NULL. The order-flow fields come from the Upstox full
-- feed, so the trigger can be studied and replayed; NULL on days recorded before them.
CREATE TABLE IF NOT EXISTS ticks (
    key        TEXT    NOT NULL,
    ts         INTEGER NOT NULL,
    ltp        REAL    NOT NULL,
    volume     INTEGER,
    oi         INTEGER,
    bid        REAL,
    ask        REAL,
    iv         REAL,
    delta      REAL,
    close_prev REAL,
    bid_qty    INTEGER,   -- quantity at the best bid
    ask_qty    INTEGER,   -- quantity at the best ask
    bid_qty5   INTEGER,   -- quantity over the five bid levels
    ask_qty5   INTEGER,   -- quantity over the five ask levels
    tbq        INTEGER,   -- total buy quantity pending
    tsq        INTEGER,   -- total sell quantity pending
    atp        REAL,      -- exchange average traded price
    ltq        INTEGER    -- last traded quantity
);
CREATE INDEX IF NOT EXISTS ix_ticks_key_ts ON ticks (key, ts);
CREATE INDEX IF NOT EXISTS ix_ticks_ts ON ticks (ts);

-- The option chain per strike per minute.
CREATE TABLE IF NOT EXISTS chain_minutes (
    idx            TEXT    NOT NULL,
    minute_ts      INTEGER NOT NULL,
    strike         REAL    NOT NULL,
    ce_ltp         REAL,
    ce_oi          INTEGER,
    ce_oi_chg_open INTEGER,
    ce_iv          REAL,
    ce_buildup     TEXT,
    pe_ltp         REAL,
    pe_oi          INTEGER,
    pe_oi_chg_open INTEGER,
    pe_iv          REAL,
    pe_buildup     TEXT,
    atm            REAL    NOT NULL,
    pcr            REAL,
    max_pain       REAL,
    PRIMARY KEY (idx, minute_ts, strike)
);

-- What the option did after each signal fired, traded or not: the yardstick for tuning.
CREATE TABLE IF NOT EXISTS signal_outcomes (
    signal_id      TEXT    PRIMARY KEY,
    end_ts         INTEGER NOT NULL,   -- horizon end, or square-off if sooner
    result         TEXT    NOT NULL,   -- open | target | stop | neither
    result_ts      INTEGER,
    best_price     REAL    NOT NULL,
    best_ts        INTEGER NOT NULL,
    worst_price    REAL    NOT NULL,
    worst_ts       INTEGER NOT NULL,
    px_1m          REAL,
    px_5m          REAL,
    px_15m         REAL,
    spot_at_fire   REAL,
    spot_pre_move  REAL,               -- spot move over the 10 minutes before firing, signed
    spot_best_move REAL,               -- best spot move after firing, in the signal direction
    final          INTEGER NOT NULL DEFAULT 0
);

-- GIFT Nifty at the previous NSE close and just before the open, one row per NSE trading
-- day, for NIFTY's opening-gap vote (§18.5). Kept so a replay reads it without Upstox.
CREATE TABLE IF NOT EXISTS gift_nifty (
    day           TEXT    PRIMARY KEY,  -- the NSE trading day, ISO
    ref_ts        INTEGER NOT NULL,     -- minute of GIFT's last close before the previous 15:30
    ref_close     REAL    NOT NULL,
    preopen_ts    INTEGER NOT NULL,     -- minute of its last close before today's open
    preopen_price REAL    NOT NULL,
    fetched_at    INTEGER NOT NULL      -- wall clock, epoch ms
);
