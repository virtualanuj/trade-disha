-- The gamma, and the rupees of time decay, a signal's target and stop counted beside its delta
-- (spec §21.5). NULL on a signal whose levels came from delta alone, a percentage or a
-- future's ATR, and on every one fired before them.
ALTER TABLE signals ADD COLUMN gamma_used REAL;
ALTER TABLE signals ADD COLUMN decay_used REAL;
