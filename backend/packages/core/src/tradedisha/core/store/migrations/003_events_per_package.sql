-- Feed events and latency per package (E77.7b, spec §13): each event says which package
-- wrote it and which app, and each latency summary which app.
ALTER TABLE feed_events ADD COLUMN source TEXT NOT NULL DEFAULT 'core';
ALTER TABLE feed_events ADD COLUMN app TEXT;
ALTER TABLE latency_samples ADD COLUMN app TEXT;

-- The events written before the packages existed, given the package that wrote them, by
-- kind and detail. This one-time fix of old data is core's, as `feed_events` is: in a
-- package's own file it would not run in an app without that package. Their app stays
-- unknown (NULL).
UPDATE feed_events SET source = 'nse'
 WHERE kind IN ('feed_gap', 'feed_gap_start', 'feed_gap_end', 'backfill', 'next_chain')
    OR (kind = 'recentre' AND detail NOT LIKE 'GOLD%' AND detail NOT LIKE 'SILVER%')
    OR (kind = 'gap_backfill' AND detail LIKE 'nse:%');
UPDATE feed_events SET source = 'bullion'
 WHERE kind IN ('bullion_gap_start', 'bullion_gap_end')
    OR (kind = 'recentre' AND (detail LIKE 'GOLD%' OR detail LIKE 'SILVER%'))
    OR (kind = 'gap_backfill' AND (detail LIKE 'mcx:%' OR detail LIKE 'spot:%'));
UPDATE feed_events SET source = 'upstox' WHERE kind = 'logout';
