-- One row an evening of the shares kept from day to day (spec §8.18): what they were worth at
-- the close, and the money that went into shares and came out of them that day. The portfolio's
-- performance is read from these; nothing is worked out for the days before the first.

CREATE TABLE IF NOT EXISTS share_portfolio_days (
    day       TEXT PRIMARY KEY,  -- ISO
    worth     REAL NOT NULL,     -- the shares held at the close, at its price
    cost      REAL NOT NULL,     -- what they were bought for, before charges
    borrowed  REAL NOT NULL,     -- the broker's part of that
    bought    REAL NOT NULL,     -- the day's purchases, charges included
    sold      REAL NOT NULL,     -- the day's sales, after charges
    dividends REAL NOT NULL,     -- the money of the events whose ex-date it was, before tax
    realised  REAL NOT NULL,     -- the net profit of the lots sold that day
    benchmark REAL               -- the index's close; NULL until it is known
) WITHOUT ROWID;
