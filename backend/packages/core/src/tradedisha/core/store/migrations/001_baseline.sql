-- Core's tables as the legacy chain (001-018) left them (spec §8.1). A database made before
-- E77.7a already has every one, so on it this file changes nothing.

-- Every 1-minute candle the app builds, index and bullion, keyed by instrument. bv/sv:
-- buyer- and seller-initiated volume, signed from the ticks (quote rule, then tick rule);
-- NULL where there is no side information (an index has no volume, backfilled minutes come
-- from the candle API without trades).
CREATE TABLE IF NOT EXISTS candles_1m (
    key       TEXT    NOT NULL,
    minute_ts INTEGER NOT NULL,
    o         REAL    NOT NULL,
    h         REAL    NOT NULL,
    l         REAL    NOT NULL,
    c         REAL    NOT NULL,
    v         INTEGER NOT NULL,
    synthetic INTEGER NOT NULL DEFAULT 0,
    bv        INTEGER,
    sv        INTEGER,
    PRIMARY KEY (key, minute_ts)
);

-- The bias at each minute close, with its full evidence (NIFTY and each bullion contract).
CREATE TABLE IF NOT EXISTS bias_minutes (
    idx            TEXT    NOT NULL,
    minute_ts      INTEGER NOT NULL,
    bias           REAL    NOT NULL,
    label          TEXT    NOT NULL,
    strength       INTEGER NOT NULL,
    breakdown_json TEXT    NOT NULL,
    PRIMARY KEY (idx, minute_ts)
);

-- Every saved set of tunable parameters, numbered and tagged; the highest version is the
-- one in force. A signal points at the version it fired under.
CREATE TABLE IF NOT EXISTS config_versions (
    version       INTEGER PRIMARY KEY,
    tag           TEXT NOT NULL,
    created_ts    INTEGER NOT NULL,
    source        TEXT NOT NULL,  -- seed | edit | revert
    reverted_from INTEGER REFERENCES config_versions(version),
    params_json   TEXT NOT NULL
);

-- Every signal, live and shadow, index and bullion. entry_ask and spread_pct: the quote at
-- the moment of firing, what a buyer would really have paid. entry_mode and shadow: which
-- rule fired it, and whether it was the live rule or the one run in shadow. flow_score:
-- the order-flow score when a trigger signal fired.
CREATE TABLE IF NOT EXISTS signals (
    id             TEXT    PRIMARY KEY,
    idx            TEXT    NOT NULL,
    minute_ts      INTEGER NOT NULL,
    ts_fired       INTEGER NOT NULL,
    direction      TEXT    NOT NULL,
    instrument_key TEXT    NOT NULL,
    trading_symbol TEXT    NOT NULL,
    strike         REAL    NOT NULL,
    expiry         TEXT    NOT NULL,
    lot_size       INTEGER NOT NULL,
    entry_price    REAL    NOT NULL,
    target_price   REAL    NOT NULL,
    stop_price     REAL    NOT NULL,
    target_basis   TEXT    NOT NULL,
    target_points  REAL,
    stop_points    REAL,
    delta_used     REAL,
    bias           REAL    NOT NULL,
    strength       INTEGER NOT NULL,
    breakdown_json TEXT    NOT NULL,
    expires_at     INTEGER NOT NULL,
    status         TEXT    NOT NULL,
    status_ts      INTEGER NOT NULL,
    entry_ask      REAL,
    spread_pct     REAL,
    entry_mode     TEXT    NOT NULL DEFAULT 'minute_close',
    shadow         INTEGER NOT NULL DEFAULT 0,
    flow_score     REAL,
    config_version INTEGER REFERENCES config_versions(version)
);
CREATE INDEX IF NOT EXISTS ix_signals_idx_ts ON signals (idx, ts_fired);

-- Index and bullion paper trades. blocked and banked: the money a trade holds while open,
-- and whether the paper bank funded it (§29.1); trades from before the bank never count.
-- signal_id is 'manual' for a trade opened by hand, and levels_edited marks a target or
-- stop changed after the fill (§28.1). The hint fields (§28.5): the hint in force, the
-- trade's best price since entry (for the give-back), and the first Book profit or Cut loss
-- it was given, to judge later what following it would have made. Advice only.
CREATE TABLE IF NOT EXISTS paper_trades (
    id                    TEXT    PRIMARY KEY,
    signal_id             TEXT    NOT NULL,
    idx                   TEXT    NOT NULL,
    instrument_key        TEXT    NOT NULL,
    trading_symbol        TEXT    NOT NULL,
    direction             TEXT    NOT NULL,
    strike                REAL    NOT NULL,
    expiry                TEXT    NOT NULL,
    lots                  INTEGER NOT NULL,
    qty                   INTEGER NOT NULL,
    signal_entry          REAL    NOT NULL,
    entry_price           REAL    NOT NULL,
    entry_ts              INTEGER NOT NULL,
    slippage              REAL    NOT NULL,
    target_price          REAL    NOT NULL,
    stop_price            REAL    NOT NULL,
    cost                  REAL    NOT NULL,
    status                TEXT    NOT NULL,
    exit_price            REAL,
    exit_ts               INTEGER,
    exit_reason           TEXT,
    exit_fill_quality     TEXT,
    exit_price_age_ms     INTEGER,
    gross                 REAL,
    net                   REAL,
    warning               TEXT,
    blocked               REAL    NOT NULL DEFAULT 0,
    banked                INTEGER NOT NULL DEFAULT 0,
    levels_edited         INTEGER NOT NULL DEFAULT 0,
    hint                  TEXT,
    hint_reason           TEXT,
    hint_ts               INTEGER,
    best_price            REAL,
    first_exit_hint       TEXT,
    first_exit_hint_ts    INTEGER,
    first_exit_hint_price REAL
);
CREATE INDEX IF NOT EXISTS ix_paper_trades_entry ON paper_trades (entry_ts);
CREATE INDEX IF NOT EXISTS ix_paper_trades_status ON paper_trades (status);

-- Every set of levels a paper trade has had: the ones it opened with, then each edit.
CREATE TABLE IF NOT EXISTS paper_trade_levels (
    id       INTEGER PRIMARY KEY,
    trade_id TEXT    NOT NULL,
    ts       INTEGER NOT NULL,  -- market time
    target   REAL    NOT NULL,
    stop     REAL    NOT NULL,
    ltp      REAL    NOT NULL,  -- the price when they were set
    source   TEXT    NOT NULL   -- entry, edit
);
CREATE INDEX IF NOT EXISTS ix_paper_trade_levels_trade ON paper_trade_levels (trade_id);

-- Every change of a paper trade's hint, oldest first; rows are never changed.
CREATE TABLE IF NOT EXISTS paper_trade_hints (
    id       INTEGER PRIMARY KEY,
    trade_id TEXT    NOT NULL,
    ts       INTEGER NOT NULL,  -- market time
    hint     TEXT    NOT NULL,  -- BOOK_PROFIT, CUT_LOSS, HOLD
    reason   TEXT    NOT NULL,
    price    REAL    NOT NULL   -- the traded instrument's price then
);
CREATE INDEX IF NOT EXISTS ix_paper_trade_hints_trade ON paper_trade_hints (trade_id);

-- The paper bank (§29.1). One account; its cash moves are a ledger: the opening deposit,
-- then a deposit or withdrawal each time the opening balance changes.
CREATE TABLE IF NOT EXISTS bank_ledger (
    id              INTEGER PRIMARY KEY,
    ts              INTEGER NOT NULL,  -- wall clock
    kind            TEXT    NOT NULL,  -- OPEN, DEPOSIT, WITHDRAW
    amount          REAL    NOT NULL,  -- always positive
    opening_balance REAL    NOT NULL,  -- the parameter after this entry
    config_version  INTEGER
);

-- Session starts and stops, gaps, backfills, recentres, logouts and tick prunes.
CREATE TABLE IF NOT EXISTS feed_events (
    ts     INTEGER NOT NULL,
    kind   TEXT    NOT NULL,
    detail TEXT    NOT NULL
);

-- One latency summary per hop per minute.
CREATE TABLE IF NOT EXISTS latency_samples (
    ts  INTEGER NOT NULL,
    hop TEXT    NOT NULL,
    p50 REAL    NOT NULL,
    p95 REAL    NOT NULL,
    p99 REAL    NOT NULL,
    n   INTEGER NOT NULL
);

-- The side markets' ticks (MCX bullion, the macro contracts, cTrader spot; old US rows),
-- kept apart from NSE's `ticks` so evening MCX trading never stretches an NSE replay. The
-- `ticks` columns plus the feed's day candle, which MCX futures carry. close_prev is written
-- only when it changes for a key, so almost every row leaves it NULL.
CREATE TABLE IF NOT EXISTS bullion_ticks (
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
    bid_qty    INTEGER,
    ask_qty    INTEGER,
    bid_qty5   INTEGER,
    ask_qty5   INTEGER,
    tbq        INTEGER,
    tsq        INTEGER,
    atp        REAL,
    ltq        INTEGER,
    day_open   REAL,
    day_high   REAL,
    day_low    REAL
);
CREATE INDEX IF NOT EXISTS ix_bullion_ticks_key_ts ON bullion_ticks (key, ts);
CREATE INDEX IF NOT EXISTS ix_bullion_ticks_ts ON bullion_ticks (ts);
