-- The days the user accepted the disclaimer (spec §10.5), with the wording they were shown. A row
-- is only ever added: it is the record that a day was accepted.
CREATE TABLE disclaimer_acceptances (
    id          INTEGER PRIMARY KEY,
    day         TEXT    NOT NULL,  -- ISO, the IST date by the wall clock
    accepted_ts INTEGER NOT NULL,  -- epoch ms
    app         TEXT    NOT NULL,  -- the app it was accepted in (TRADEDISHA_APP)
    via         TEXT    NOT NULL CHECK (via IN ('web', 'cli')),  -- the page or API; the command
    text        TEXT    NOT NULL
);
CREATE INDEX disclaimer_acceptances_day ON disclaimer_acceptances (day);
