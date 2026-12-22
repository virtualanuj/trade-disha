-- The exchanges' holidays and special sessions, as the exchange feed's broker lists them
-- (enhancement 88, spec §4.1). Only days that differ from the usual: both times NULL is shut all
-- day, else the exchange trades between them. The home's holiday files correct it day by day.
CREATE TABLE IF NOT EXISTS market_days (
    exchange   TEXT    NOT NULL,  -- NSE, MCX
    day        TEXT    NOT NULL,  -- ISO
    opens      TEXT,              -- HH:MM IST
    closes     TEXT,
    note       TEXT    NOT NULL,  -- "Christmas"
    fetched_at INTEGER NOT NULL,  -- epoch ms
    PRIMARY KEY (exchange, day)
) WITHOUT ROWID;
