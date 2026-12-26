-- The market day each level was last set, ISO (spec §8.13): a split divides only those from before
-- its ex-date. NULL: set before this was kept.
ALTER TABLE share_levels ADD COLUMN target_day TEXT;
ALTER TABLE share_levels ADD COLUMN stop_day TEXT;
