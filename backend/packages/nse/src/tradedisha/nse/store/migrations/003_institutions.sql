-- What FIIs and DIIs bought and sold each day (enhancement 93, spec §19.6), published in the
-- evening and read by NIFTY's macro votes on the next trading day.
CREATE TABLE institution_days (
    day        TEXT    NOT NULL,  -- the day traded, ISO
    investor   TEXT    NOT NULL,  -- FII, DII
    segment    TEXT    NOT NULL,  -- index_futures, cash
    bought     REAL    NOT NULL,  -- contracts for index_futures, ₹ crore for cash
    sold       REAL    NOT NULL,
    long       INTEGER NOT NULL,  -- contracts held at the day's end; 0 for cash
    short      INTEGER NOT NULL,
    fetched_at INTEGER NOT NULL,  -- wall clock, epoch ms
    PRIMARY KEY (day, investor, segment)
) WITHOUT ROWID;
