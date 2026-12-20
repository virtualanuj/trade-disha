-- How a paper trade's money moves (enhancement 82, spec §8.9): what left the bank when it
-- opened and when it closed (never above zero), what its close brings in later, and the day
-- that arrives (ISO). All NULL on a trade opened before this, whose money was blocked while it
-- was open and whose net settled when it closed.
ALTER TABLE paper_trades ADD COLUMN opening_cash REAL;
ALTER TABLE paper_trades ADD COLUMN closing_cash REAL;
ALTER TABLE paper_trades ADD COLUMN arriving REAL;
ALTER TABLE paper_trades ADD COLUMN arrives_on TEXT;
