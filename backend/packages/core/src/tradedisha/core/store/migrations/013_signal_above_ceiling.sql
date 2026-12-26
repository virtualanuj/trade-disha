-- 1 on a signal fired with |bias| above the entry ceiling (spec §7.4): recorded and scored like
-- a shadow signal (`shadow` is 1 on it too), never offered. 0 on every other; NULL on those
-- fired before the ceiling, which means the same.
ALTER TABLE signals ADD COLUMN above_ceiling INTEGER;
