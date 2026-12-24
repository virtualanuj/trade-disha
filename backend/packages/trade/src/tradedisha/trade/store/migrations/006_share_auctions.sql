-- Orders outside continuous trading (spec §8.16). Why an order lapsed, where it was not just the
-- end of its day: outside the day's price limits, or not reached by the closing auction.
ALTER TABLE paper_orders ADD COLUMN note TEXT;
-- 0 while an order placed before its day's open waits for the opening auction.
ALTER TABLE paper_orders ADD COLUMN entered INTEGER NOT NULL DEFAULT 1;
