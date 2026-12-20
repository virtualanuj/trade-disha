-- What a paper trade's orders are charged (enhancement 82, spec §8.8): the rates in force when
-- it opened, as JSON. NULL on a trade from before them, whose `cost` is one flat figure.
ALTER TABLE paper_trades ADD COLUMN rates TEXT;
