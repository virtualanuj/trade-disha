-- Cleanup per app (E77.7c, spec §10.4): which markets need each side-market key's ticks on
-- each IST day (`bullion_ticks` only: `ticks` is nse's alone), and how far each store's
-- prune has let go. A day of a key's ticks is deleted once every owner has let go of it.
CREATE TABLE IF NOT EXISTS tick_owners (
    day    TEXT NOT NULL,  -- IST calendar day, ISO
    key    TEXT NOT NULL,
    market TEXT NOT NULL,  -- a market package: macro, bullion
    PRIMARY KEY (day, key, market)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS prune_marks (
    store     TEXT PRIMARY KEY,  -- a store id (`TickStoreKind.id`): nse, bullion, spot, macro
    until_day TEXT NOT NULL      -- ticks up to and including this IST day are let go
);

-- The ticks recorded before owners were, given owners by segment alone (the owner's call,
-- 18/12/2026), erring toward keeping: an MCX key may be crude (macro's), a metal's
-- option (bullion's) or the near gold or silver future (both), so it counts as both.
CREATE TEMP TABLE _recorded AS
    SELECT DISTINCT key, (ts + 19800000) / 86400000 AS d FROM bullion_ticks;
INSERT OR IGNORE INTO tick_owners (day, key, market)
    SELECT date(d * 86400, 'unixepoch'), key, 'macro' FROM _recorded
     WHERE key LIKE 'NCD\_FO|%' ESCAPE '\' OR key LIKE 'MCX\_FO|%' ESCAPE '\';
INSERT OR IGNORE INTO tick_owners (day, key, market)
    SELECT date(d * 86400, 'unixepoch'), key, 'bullion' FROM _recorded
     WHERE key LIKE 'MCX\_FO|%' ESCAPE '\' OR key LIKE 'CT|%' OR key LIKE 'US|%';
DROP TABLE _recorded;
