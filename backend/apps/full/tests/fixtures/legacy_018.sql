-- The schema the legacy migration chain (core:store/migrations/001-018, retired in
-- E77.7a; git keeps it at 4c562c5) left in an empty database: each object's sqlite_master
-- SQL. Generated once from that chain; test_schema.py compares the per-package baselines
-- with it. Never edited.

CREATE TABLE app_state (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE sessions (
    id          INTEGER PRIMARY KEY,
    token       TEXT NOT NULL,
    obtained_at INTEGER NOT NULL,
    expires_at  INTEGER NOT NULL
);

CREATE TABLE instruments (
    instrument_key  TEXT NOT NULL,
    trading_symbol  TEXT NOT NULL,
    exchange        TEXT NOT NULL,
    segment         TEXT NOT NULL,
    name            TEXT NOT NULL,
    instrument_type TEXT NOT NULL,
    expiry          TEXT,
    strike          REAL,
    lot_size        INTEGER NOT NULL,
    tick_size       REAL NOT NULL,
    loaded_on       TEXT NOT NULL,
    PRIMARY KEY (instrument_key, loaded_on)
);

CREATE TABLE ticks (
    key    TEXT    NOT NULL,
    ts     INTEGER NOT NULL,
    ltp    REAL    NOT NULL,
    volume INTEGER,
    oi     INTEGER,
    bid    REAL,
    ask    REAL,
    iv     REAL,
    delta  REAL
, close_prev REAL, bid_qty INTEGER, ask_qty INTEGER, bid_qty5 INTEGER, ask_qty5 INTEGER, tbq INTEGER, tsq INTEGER, atp REAL, ltq INTEGER);

CREATE TABLE feed_events (
    ts     INTEGER NOT NULL,
    kind   TEXT    NOT NULL,
    detail TEXT    NOT NULL
);

CREATE TABLE latency_samples (
    ts  INTEGER NOT NULL,
    hop TEXT    NOT NULL,
    p50 REAL    NOT NULL,
    p95 REAL    NOT NULL,
    p99 REAL    NOT NULL,
    n   INTEGER NOT NULL
);

CREATE TABLE chain_minutes (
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

CREATE TABLE candles_1m (
    key       TEXT    NOT NULL,
    minute_ts INTEGER NOT NULL,
    o         REAL    NOT NULL,
    h         REAL    NOT NULL,
    l         REAL    NOT NULL,
    c         REAL    NOT NULL,
    v         INTEGER NOT NULL,
    synthetic INTEGER NOT NULL DEFAULT 0, bv INTEGER, sv INTEGER,
    PRIMARY KEY (key, minute_ts)
);

CREATE TABLE bias_minutes (
    idx            TEXT    NOT NULL,
    minute_ts      INTEGER NOT NULL,
    bias           REAL    NOT NULL,
    label          TEXT    NOT NULL,
    strength       INTEGER NOT NULL,
    breakdown_json TEXT    NOT NULL,
    PRIMARY KEY (idx, minute_ts)
);

CREATE TABLE signals (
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
    status_ts      INTEGER NOT NULL
, entry_ask REAL, spread_pct REAL, entry_mode TEXT NOT NULL DEFAULT 'minute_close', shadow INTEGER NOT NULL DEFAULT 0, flow_score REAL, config_version INTEGER REFERENCES config_versions(version));

CREATE TABLE paper_trades (
    id                TEXT    PRIMARY KEY,
    signal_id         TEXT    NOT NULL,
    idx               TEXT    NOT NULL,
    instrument_key    TEXT    NOT NULL,
    trading_symbol    TEXT    NOT NULL,
    direction         TEXT    NOT NULL,
    strike            REAL    NOT NULL,
    expiry            TEXT    NOT NULL,
    lots              INTEGER NOT NULL,
    qty               INTEGER NOT NULL,
    signal_entry      REAL    NOT NULL,
    entry_price       REAL    NOT NULL,
    entry_ts          INTEGER NOT NULL,
    slippage          REAL    NOT NULL,
    target_price      REAL    NOT NULL,
    stop_price        REAL    NOT NULL,
    cost              REAL    NOT NULL,
    status            TEXT    NOT NULL,
    exit_price        REAL,
    exit_ts           INTEGER,
    exit_reason       TEXT,
    exit_fill_quality TEXT,
    exit_price_age_ms INTEGER,
    gross             REAL,
    net               REAL,
    warning           TEXT
, blocked REAL NOT NULL DEFAULT 0, banked INTEGER NOT NULL DEFAULT 0, levels_edited INTEGER NOT NULL DEFAULT 0, hint TEXT, hint_reason TEXT, hint_ts INTEGER, best_price REAL, first_exit_hint TEXT, first_exit_hint_ts INTEGER, first_exit_hint_price REAL);

CREATE TABLE signal_outcomes (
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

CREATE TABLE config_versions (
    version       INTEGER PRIMARY KEY,
    tag           TEXT NOT NULL,
    created_ts    INTEGER NOT NULL,
    source        TEXT NOT NULL,  -- seed | edit | revert
    reverted_from INTEGER REFERENCES config_versions(version),
    params_json   TEXT NOT NULL
);

CREATE TABLE bullion_ticks (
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

CREATE TABLE gift_nifty (
    day           TEXT    PRIMARY KEY,  -- the NSE trading day, ISO
    ref_ts        INTEGER NOT NULL,     -- minute of GIFT's last close before the previous 15:30
    ref_close     REAL    NOT NULL,
    preopen_ts    INTEGER NOT NULL,     -- minute of its last close before today's open
    preopen_price REAL    NOT NULL,
    fetched_at    INTEGER NOT NULL      -- wall clock, epoch ms
);

CREATE TABLE bank_ledger (
    id              INTEGER PRIMARY KEY,
    ts              INTEGER NOT NULL,  -- wall clock
    kind            TEXT    NOT NULL,  -- OPEN, DEPOSIT, WITHDRAW
    amount          REAL    NOT NULL,  -- always positive
    opening_balance REAL    NOT NULL,  -- the parameter after this entry
    config_version  INTEGER
);

CREATE TABLE paper_trade_levels (
    id       INTEGER PRIMARY KEY,
    trade_id TEXT    NOT NULL,
    ts       INTEGER NOT NULL,  -- market time
    target   REAL    NOT NULL,
    stop     REAL    NOT NULL,
    ltp      REAL    NOT NULL,  -- the price when they were set
    source   TEXT    NOT NULL   -- entry, edit
);

CREATE TABLE paper_trade_hints (
    id       INTEGER PRIMARY KEY,
    trade_id TEXT    NOT NULL,
    ts       INTEGER NOT NULL,  -- market time
    hint     TEXT    NOT NULL,  -- BOOK_PROFIT, CUT_LOSS, HOLD
    reason   TEXT    NOT NULL,
    price    REAL    NOT NULL   -- the traded instrument's price then
);

CREATE TABLE ctrader_credentials (
    id            INTEGER PRIMARY KEY,
    client_id     TEXT NOT NULL DEFAULT '',
    client_secret TEXT NOT NULL DEFAULT '',
    access_token  TEXT NOT NULL DEFAULT '',
    refresh_token TEXT NOT NULL DEFAULT '',
    expires_at    INTEGER,          -- epoch ms; NULL without an access token
    saved_at      INTEGER NOT NULL,
    source        TEXT NOT NULL     -- saved, refreshed or forgotten
);

CREATE INDEX ix_ticks_key_ts ON ticks (key, ts);

CREATE INDEX ix_ticks_ts ON ticks (ts);

CREATE INDEX ix_signals_idx_ts ON signals (idx, ts_fired);

CREATE INDEX ix_paper_trades_entry ON paper_trades (entry_ts);

CREATE INDEX ix_paper_trades_status ON paper_trades (status);

CREATE INDEX ix_bullion_ticks_key_ts ON bullion_ticks (key, ts);

CREATE INDEX ix_bullion_ticks_ts ON bullion_ticks (ts);

CREATE INDEX ix_paper_trade_levels_trade ON paper_trade_levels (trade_id);

CREATE INDEX ix_paper_trade_hints_trade ON paper_trade_hints (trade_id);
