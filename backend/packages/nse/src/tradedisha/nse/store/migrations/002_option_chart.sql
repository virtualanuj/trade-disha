-- The chart of an expiry week's middle strikes (enhancement 89, spec §18.4). Fetched from the
-- broker the first time it is opened and on Refresh, and read from here every other time.

-- One option contract. The broker gives an expired contract's instrument key to a later one, so
-- the candles hang on this id, never on the key.
CREATE TABLE option_contracts (
    id         INTEGER PRIMARY KEY,
    idx        TEXT    NOT NULL,
    expiry     TEXT    NOT NULL,  -- ISO
    strike     REAL    NOT NULL,
    side       TEXT    NOT NULL,  -- CE, PE
    key        TEXT    NOT NULL,
    done_to    TEXT,              -- ISO: its days up to this one are stored whole
    fetched_at INTEGER,           -- epoch ms: when it was last brought up to date
    UNIQUE (idx, expiry, strike, side)
);

CREATE TABLE option_candles (
    contract_id INTEGER NOT NULL REFERENCES option_contracts (id),
    minute_ts   INTEGER NOT NULL,
    o           REAL    NOT NULL,
    h           REAL    NOT NULL,
    l           REAL    NOT NULL,
    c           REAL    NOT NULL,
    v           INTEGER NOT NULL,
    PRIMARY KEY (contract_id, minute_ts)
) WITHOUT ROWID;

-- What the chart of one expiry shows: the days from `start_day` and the strikes chosen when it
-- was last fetched.
CREATE TABLE option_charts (
    idx        TEXT    NOT NULL,
    expiry     TEXT    NOT NULL,
    start_day  TEXT    NOT NULL,
    strikes    TEXT    NOT NULL,  -- JSON list, ascending
    fetched_at INTEGER NOT NULL,  -- epoch ms
    PRIMARY KEY (idx, expiry)
) WITHOUT ROWID;
