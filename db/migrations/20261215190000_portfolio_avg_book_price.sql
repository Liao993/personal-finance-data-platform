-- migrate:up
-- Average book price per unit of a holding (2026-12-15), as the broker app
-- shows it, in the holding's own currency. Optional: empty = unknown.
-- Used only for book value and unrealized gain on the Investment Portfolio
-- page (dividends are not included). Cash holdings: book value = the amount.
ALTER TABLE portfolio_holdings ADD COLUMN IF NOT EXISTS avg_book_price NUMERIC(14, 4);

ALTER TABLE portfolio_holdings DROP CONSTRAINT IF EXISTS chk_avg_book_price;
ALTER TABLE portfolio_holdings ADD CONSTRAINT chk_avg_book_price
    CHECK (avg_book_price IS NULL OR avg_book_price > 0);

COMMENT ON COLUMN portfolio_holdings.avg_book_price IS
    'Average book price per unit in the holding currency (broker app); NULL = unknown.';

-- migrate:down
ALTER TABLE portfolio_holdings DROP COLUMN IF EXISTS avg_book_price;
