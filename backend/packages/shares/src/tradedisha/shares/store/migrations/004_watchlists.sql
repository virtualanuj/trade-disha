-- The trader's watchlists (spec §27.8): any number of named lists of shares. A share in any of
-- them is streamed and recorded. They take the place of `share_picks`, whose shares become the
-- first list; that table is read no more.
CREATE TABLE IF NOT EXISTS share_watchlists (
    id       INTEGER PRIMARY KEY,
    name     TEXT    NOT NULL UNIQUE,
    position INTEGER NOT NULL            -- its place among the lists, from 0
);

CREATE TABLE IF NOT EXISTS share_watchlist_shares (
    list_id  INTEGER NOT NULL REFERENCES share_watchlists (id) ON DELETE CASCADE,
    symbol   TEXT    NOT NULL,
    key      TEXT    NOT NULL,           -- NSE_EQ|<ISIN>, as it was when added: a split changes it
    position INTEGER NOT NULL,           -- its place in the list, from 0
    PRIMARY KEY (list_id, symbol)
) WITHOUT ROWID;

INSERT INTO share_watchlists (name, position)
SELECT 'My list', 0
WHERE EXISTS (SELECT 1 FROM share_picks)
  AND NOT EXISTS (SELECT 1 FROM share_watchlists);

INSERT OR IGNORE INTO share_watchlist_shares (list_id, symbol, key, position)
SELECT (SELECT id FROM share_watchlists WHERE name = 'My list'),
       symbol,
       key,
       ROW_NUMBER() OVER (ORDER BY added_ts, symbol) - 1
FROM share_picks
WHERE EXISTS (SELECT 1 FROM share_watchlists WHERE name = 'My list');
