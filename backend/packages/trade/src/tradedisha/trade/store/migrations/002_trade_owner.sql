-- Whose trade and whose money (enhancement 94, spec §8.11): a `users` id. Everything from before
-- is the owner's, user 1, and so is everything where accounts are off. A trade's levels, hints
-- and evening settlements follow the trade.
ALTER TABLE paper_trades ADD COLUMN user_id INTEGER NOT NULL DEFAULT 1;
ALTER TABLE bank_ledger ADD COLUMN user_id INTEGER NOT NULL DEFAULT 1;
-- which signals a trader has taken
CREATE INDEX IF NOT EXISTS ix_paper_trades_taken ON paper_trades (user_id, signal_id);
