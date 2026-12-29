-- A year of each listed share's days, as the broker gives them (spec §32.6): kept so that a
-- restart asks only for the days since. A share whose history the broker restated (a bonus
-- changes every earlier price) is read afresh.
CREATE TABLE IF NOT EXISTS share_days (
    key TEXT    NOT NULL,   -- NSE_EQ|<ISIN>
    day TEXT    NOT NULL,   -- ISO date, IST
    o   REAL    NOT NULL,
    h   REAL    NOT NULL,
    l   REAL    NOT NULL,
    c   REAL    NOT NULL,
    v   INTEGER NOT NULL,
    PRIMARY KEY (key, day)
) WITHOUT ROWID;
