-- Shares sold before they are bought (spec §8.14). A short lot is opened by its sale and closed
-- by the purchase, so in its row `day`, `ts`, `price`, `charges` and `order_id` are the sale's
-- and the `sold_`/`sale_` columns are the purchase's. One that nobody sold back has the product
-- AUCTION and is bought in on its `settles_on`.

ALTER TABLE paper_orders ADD COLUMN short INTEGER NOT NULL DEFAULT 0;  -- 1: opens or closes one
ALTER TABLE share_lots ADD COLUMN short INTEGER NOT NULL DEFAULT 0;
