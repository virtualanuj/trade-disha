-- The paper trading of shares (spec §8.12): orders, what filled them, the lots they left, the
-- targets and stops, and every move of the bank's money they made.

CREATE TABLE IF NOT EXISTS paper_orders (
    id          TEXT PRIMARY KEY,
    symbol      TEXT    NOT NULL,
    key         TEXT    NOT NULL,  -- the instrument's
    side        TEXT    NOT NULL,  -- BUY, SELL
    product     TEXT    NOT NULL,  -- DELIVERY, INTRADAY
    qty         INTEGER NOT NULL,
    limit_price REAL,              -- NULL: a market order
    reason      TEXT    NOT NULL,  -- hand, target, stop, square_off
    day         TEXT    NOT NULL,  -- the day it is good for, ISO
    placed_ts   INTEGER NOT NULL,  -- epoch ms, market time
    state       TEXT    NOT NULL,  -- open, filled, lapsed (the day ended), withdrawn
    done_ts     INTEGER,           -- when it stopped being open
    quality     TEXT    NOT NULL,  -- live, after_gap, stale (at a recorded price, later)
    filled      INTEGER NOT NULL,  -- shares so far
    value       REAL    NOT NULL,  -- rupees traded so far
    netted      REAL    NOT NULL,  -- the part of `value` charged as intraday
    charged     REAL    NOT NULL,  -- its charges so far
    dp          INTEGER NOT NULL,  -- 1: it carries the day's depository charge for the share
    reserved    REAL    NOT NULL,  -- the money kept free for the part still waiting
    estimate    REAL    NOT NULL,  -- the price the waiting part is reckoned at
    margin_pct  REAL,              -- an intraday order's margin, % of its value
    target      REAL,              -- set on the shares when they are bought
    stop        REAL,
    rates       TEXT    NOT NULL   -- the charges in force when it was placed, JSON
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS paper_orders_day ON paper_orders (day);
CREATE INDEX IF NOT EXISTS paper_orders_open ON paper_orders (state) WHERE state = 'open';

CREATE TABLE IF NOT EXISTS paper_fills (
    id       INTEGER PRIMARY KEY,
    order_id TEXT    NOT NULL,
    ts       INTEGER NOT NULL,
    price    REAL    NOT NULL,
    qty      INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS paper_fills_order ON paper_fills (order_id);

-- Shares bought at one price by one order. A sale of part of a lot splits it in two rows.
CREATE TABLE IF NOT EXISTS share_lots (
    id           TEXT PRIMARY KEY,
    symbol       TEXT    NOT NULL,
    key          TEXT    NOT NULL,
    product      TEXT    NOT NULL,
    order_id     TEXT    NOT NULL,  -- the order that bought it
    day          TEXT    NOT NULL,  -- ISO
    settles_on   TEXT    NOT NULL,  -- the day the shares are in the account, ISO
    ts           INTEGER NOT NULL,
    qty          INTEGER NOT NULL,
    price        REAL    NOT NULL,
    charges      REAL    NOT NULL,  -- its part of the purchase's
    margin       REAL    NOT NULL,  -- held in the bank while an intraday lot is open
    sale_id      TEXT,              -- the order that sold it; NULL while held, with the rest
    sold_day     TEXT,
    sold_ts      INTEGER,
    sold_price   REAL,
    sale_charges REAL    NOT NULL,  -- its part of the sale's
    reason       TEXT               -- why it was sold: hand, target, stop, square_off
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS share_lots_order ON share_lots (order_id);
CREATE INDEX IF NOT EXISTS share_lots_sale ON share_lots (sale_id);
CREATE INDEX IF NOT EXISTS share_lots_sold ON share_lots (sold_ts);

-- The target and the stop on a share held; either may be missing.
CREATE TABLE IF NOT EXISTS share_levels (
    symbol  TEXT NOT NULL,
    product TEXT NOT NULL,
    target  REAL,
    stop    REAL,
    PRIMARY KEY (symbol, product)
) WITHOUT ROWID;

-- What each fill did to the paper bank. Rows are only ever added.
CREATE TABLE IF NOT EXISTS bank_moves (
    id       INTEGER PRIMARY KEY,
    ts       INTEGER NOT NULL,  -- epoch ms, market time
    kind     TEXT    NOT NULL,  -- BUY, SELL (delivery); MARGIN, RELEASE (intraday)
    order_id TEXT    NOT NULL,
    symbol   TEXT    NOT NULL,
    qty      INTEGER NOT NULL,
    cash     REAL    NOT NULL,  -- at once: below zero leaves the bank
    held     REAL    NOT NULL,  -- the change in the margin held
    due      REAL    NOT NULL,  -- arrives on `due_on`
    usable   REAL    NOT NULL,  -- the part of `due` that can be spent before it arrives
    due_on   TEXT,              -- ISO; NULL when nothing arrives
    charges  REAL    NOT NULL   -- already in `cash` or `due`
);
CREATE INDEX IF NOT EXISTS bank_moves_due ON bank_moves (due_on);
