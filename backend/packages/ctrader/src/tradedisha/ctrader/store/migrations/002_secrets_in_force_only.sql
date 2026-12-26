-- Only the newest row, the set in force, keeps its client secret and tokens (spec §15.1): a
-- token saved over, swapped by a refresh or forgotten is not left in the file. The older
-- rows stay as the history of each save, refresh and forget: when, and which.
UPDATE ctrader_credentials
   SET client_secret = '', access_token = '', refresh_token = ''
 WHERE id < (SELECT MAX(id) FROM ctrader_credentials);
