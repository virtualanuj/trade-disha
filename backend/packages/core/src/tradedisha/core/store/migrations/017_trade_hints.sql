-- Enhancement 64 (spec §10.6): a hint on each open paper trade, Book profit, Cut loss or
-- Hold, with its reason. Advice only. The hint in force, the trade's best price since entry
-- (for the give-back), and the first Book profit or Cut loss it was given, to judge later
-- what following it would have made.
ALTER TABLE paper_trades ADD COLUMN hint TEXT;
ALTER TABLE paper_trades ADD COLUMN hint_reason TEXT;
ALTER TABLE paper_trades ADD COLUMN hint_ts INTEGER;
ALTER TABLE paper_trades ADD COLUMN best_price REAL;
ALTER TABLE paper_trades ADD COLUMN first_exit_hint TEXT;
ALTER TABLE paper_trades ADD COLUMN first_exit_hint_ts INTEGER;
ALTER TABLE paper_trades ADD COLUMN first_exit_hint_price REAL;

-- Every change of a trade's hint, oldest first; rows are never changed.
CREATE TABLE IF NOT EXISTS paper_trade_hints (
    id       INTEGER PRIMARY KEY,
    trade_id TEXT    NOT NULL,
    ts       INTEGER NOT NULL,  -- market time
    hint     TEXT    NOT NULL,  -- BOOK_PROFIT, CUT_LOSS, HOLD
    reason   TEXT    NOT NULL,
    price    REAL    NOT NULL   -- the traded instrument's price then
);
CREATE INDEX IF NOT EXISTS ix_paper_trade_hints_trade ON paper_trade_hints (trade_id);
