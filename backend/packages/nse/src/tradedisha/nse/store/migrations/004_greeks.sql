-- An option's greeks as the feed sends them (spec §19.2). On `ticks`, NULL where none of the
-- four has changed since the key's last stored ones; NULL on every row from before them.
ALTER TABLE ticks ADD COLUMN gamma REAL;
ALTER TABLE ticks ADD COLUMN theta REAL;
ALTER TABLE ticks ADD COLUMN vega REAL;
ALTER TABLE ticks ADD COLUMN rho REAL;

ALTER TABLE chain_minutes ADD COLUMN ce_delta REAL;
ALTER TABLE chain_minutes ADD COLUMN ce_gamma REAL;
ALTER TABLE chain_minutes ADD COLUMN ce_theta REAL;
ALTER TABLE chain_minutes ADD COLUMN ce_vega REAL;
ALTER TABLE chain_minutes ADD COLUMN ce_rho REAL;
ALTER TABLE chain_minutes ADD COLUMN pe_delta REAL;
ALTER TABLE chain_minutes ADD COLUMN pe_gamma REAL;
ALTER TABLE chain_minutes ADD COLUMN pe_theta REAL;
ALTER TABLE chain_minutes ADD COLUMN pe_vega REAL;
ALTER TABLE chain_minutes ADD COLUMN pe_rho REAL;

-- The signal's option as it fired: IV a fraction, as on `ticks` (spec §21.3).
ALTER TABLE signal_outcomes ADD COLUMN iv REAL;
ALTER TABLE signal_outcomes ADD COLUMN delta REAL;
ALTER TABLE signal_outcomes ADD COLUMN gamma REAL;
ALTER TABLE signal_outcomes ADD COLUMN theta REAL;
ALTER TABLE signal_outcomes ADD COLUMN vega REAL;
ALTER TABLE signal_outcomes ADD COLUMN rho REAL;
