-- Shares bought with borrowed money (spec §8.15): lots of the product MTF. Their `margin` is what
-- the trader has put behind the loan.

ALTER TABLE share_lots ADD COLUMN borrowed REAL NOT NULL DEFAULT 0;  -- the broker's part of the cost
ALTER TABLE share_lots ADD COLUMN interest REAL NOT NULL DEFAULT 0;  -- what the loan has cost so far
ALTER TABLE share_lots ADD COLUMN marked   TEXT;  -- the evening its margin was last worked out, ISO
ALTER TABLE share_lots ADD COLUMN call_due TEXT;  -- sold on this day unless margin is added, ISO
-- 1: it carries the day's fee for pledging the share, or for freeing it
ALTER TABLE paper_orders ADD COLUMN pledge INTEGER NOT NULL DEFAULT 0;
