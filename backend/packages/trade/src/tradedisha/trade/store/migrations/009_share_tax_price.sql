-- What a tax return counts each share as having cost, where a bonus makes it another sum than
-- `price` (spec §30.8): nothing for the shares given, and the whole of the purchase for those they
-- came from. NULL: the price.
ALTER TABLE share_lots ADD COLUMN tax_price REAL;
