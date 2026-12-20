-- Trades carried overnight (enhancement 82, spec §8.10). `product` is the trader's choice,
-- INTRADAY or CARRY; every trade from before was intraday. `square_off_day` (ISO) is the day a
-- trade switched back from CARRY is squared off; NULL: its entry day. `call_due` (epoch ms) is
-- when a carried future is closed unless the paper bank is funded again; NULL: no margin call.
ALTER TABLE paper_trades ADD COLUMN product TEXT NOT NULL DEFAULT 'INTRADAY';
ALTER TABLE paper_trades ADD COLUMN square_off_day TEXT;
ALTER TABLE paper_trades ADD COLUMN call_due INTEGER;
