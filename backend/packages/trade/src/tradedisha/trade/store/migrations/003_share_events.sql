-- What companies do to the shares held (spec §8.13): dividends, bonuses, splits, what the app
-- could not work out, and what the trader put right by hand.

CREATE TABLE IF NOT EXISTS share_events (
    id      INTEGER PRIMARY KEY,
    symbol  TEXT    NOT NULL,
    kind    TEXT    NOT NULL,  -- DIVIDEND, BONUS, SPLIT, OTHER, SUSPECT (a price or an ISIN that
                               -- does not fit yesterday's), HAND (a correction)
    ex_day  TEXT    NOT NULL,  -- those who held the evening before are entitled, ISO
    label   TEXT    NOT NULL,  -- tells apart two of a kind on one day: Final, Special
    note    TEXT    NOT NULL,  -- the broker's words, or the reason
    amount  REAL    NOT NULL,  -- a dividend's rupees a share
    gives   INTEGER NOT NULL,  -- `gives` shares after it for every `per` before
    per     INTEGER NOT NULL,
    state   TEXT    NOT NULL,  -- coming, applied, by_hand (waits for the trader), cleared,
                               -- corrected, dismissed
    seen_ts INTEGER NOT NULL,  -- epoch ms, market time
    qty     INTEGER NOT NULL DEFAULT 0,  -- the shares entitled
    added   INTEGER NOT NULL DEFAULT 0,  -- the shares it gave
    gross   REAL    NOT NULL DEFAULT 0,  -- the money it brought, before tax
    tax     REAL    NOT NULL DEFAULT 0,  -- held back from a dividend
    cost    REAL    NOT NULL DEFAULT 0,  -- a correction's change in what the holding cost
    pays_on TEXT,                        -- the day the money arrives, ISO
    UNIQUE (symbol, kind, ex_day, label)
);

-- the bonus that gave the shares; they cannot be sold before `settles_on`
ALTER TABLE share_lots ADD COLUMN event_id INTEGER;
