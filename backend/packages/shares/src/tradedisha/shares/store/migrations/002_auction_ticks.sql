-- A share's opening and closing auctions (spec §8.16), as the feed sends them while one is on:
-- NULL means that there is none.
ALTER TABLE share_ticks ADD COLUMN iep       REAL;     -- the price it would trade at now
ALTER TABLE share_ticks ADD COLUMN ieq       INTEGER;  -- and how many shares
ALTER TABLE share_ticks ADD COLUMN ref_price REAL;     -- what its price limits are reckoned from
