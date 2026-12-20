-- A carried future's evening settlements (enhancement 82, spec §8.10): one row per trade and
-- trading day it was held through. The day's change in its profit or loss moves at once: a loss
-- leaves the bank that evening (`cash`, never above zero), a gain comes in on the next working
-- day (`arriving`, never below zero, on `arrives_on`). The key makes each evening settled once.
CREATE TABLE IF NOT EXISTS paper_trade_marks (
    trade_id   TEXT    NOT NULL,
    day        TEXT    NOT NULL,  -- the trading day settled, ISO
    ts         INTEGER NOT NULL,  -- epoch ms: when the contract stopped trading that day
    price      REAL    NOT NULL,  -- its closing price
    gross      REAL    NOT NULL,  -- the whole trade's P&L at that price, before charges
    cash       REAL    NOT NULL,
    arriving   REAL    NOT NULL,
    arrives_on TEXT,              -- ISO; NULL when nothing arrives
    held       REAL    NOT NULL,  -- the change in the margin the trade holds
    PRIMARY KEY (trade_id, day)
) WITHOUT ROWID;
