-- An option's gamma, theta, vega and rho beside its delta, as the feed sends them (spec §19.2).
-- NULL where none of the four has changed since the key's last stored ones, and on ticks
-- recorded before them.
ALTER TABLE bullion_ticks ADD COLUMN gamma REAL;
ALTER TABLE bullion_ticks ADD COLUMN theta REAL;
ALTER TABLE bullion_ticks ADD COLUMN vega REAL;
ALTER TABLE bullion_ticks ADD COLUMN rho REAL;
