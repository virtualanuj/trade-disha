-- The closing chain of an expiry day the app did not record to the end (spec §18.5), fetched from
-- the broker's history once and read from here every other time. The recorded ones are in
-- `chain_minutes`, which keeps only what the app saw live.
CREATE TABLE expiry_closes (
    idx        TEXT    NOT NULL,
    expiry     TEXT    NOT NULL,  -- ISO
    strike     REAL    NOT NULL,
    side       TEXT    NOT NULL,  -- CE, PE
    ltp        REAL,
    open_ltp   REAL,              -- the expiry day's first price
    oi         INTEGER,
    oi_open    INTEGER,           -- the day before's last open interest
    buildup    TEXT    NOT NULL,  -- over the last minute traded
    atm        REAL    NOT NULL,
    closed_ts  INTEGER NOT NULL,  -- epoch ms: the close
    fetched_at INTEGER NOT NULL,  -- epoch ms
    PRIMARY KEY (idx, expiry, strike, side)
) WITHOUT ROWID;
