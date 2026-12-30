-- The evening whose row counted an event's money (spec §30.7): one done after its own day's
-- evening is in a later one, once. NULL: in none yet.
ALTER TABLE share_events ADD COLUMN evening TEXT;
-- What the shares a correction moved to the trading day before had cost on their own day, charges
-- included: no lot says it any more.
ALTER TABLE share_events ADD COLUMN bought REAL NOT NULL DEFAULT 0;
-- The evenings already written stay as they are, with what they left out.
UPDATE share_events SET evening = ex_day
WHERE state = 'applied'
  AND ex_day <= COALESCE((SELECT MAX(day) FROM share_portfolio_days), ex_day);
