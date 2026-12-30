-- `app_state` and `instruments` came with the first schema and were never read: the
-- instrument master is read into memory from the day's cached file (§16.1). Both were
-- checked to be empty in the live database before they were dropped.
DROP TABLE IF EXISTS app_state;
DROP TABLE IF EXISTS instruments;
