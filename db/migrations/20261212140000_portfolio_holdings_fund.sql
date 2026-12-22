-- migrate:up
-- Each holding gets a fund (fund_categories.name), so the Portfolio page can
-- split Retirement / Medium-term / Travel by fund instead of guessing from
-- the account name (one TFSA account can hold money of several funds).
ALTER TABLE portfolio_holdings ADD COLUMN IF NOT EXISTS fund_category VARCHAR(255);

-- Backfill from the old account-name keywords, only where a fund has the
-- matching role. Anything else stays NULL ("No fund") and is set on the
-- Portfolio page (Manage Holdings > Edit).
UPDATE portfolio_holdings h
SET fund_category = f.name
FROM fund_categories f
WHERE h.fund_category IS NULL
  AND (   (f.role = 'retirement'  AND h.account_name ILIKE '%Retire%')
       OR (f.role = 'medium_term' AND h.account_name ILIKE '%Medium%')
       OR (f.role = 'travel'      AND h.account_name ILIKE '%Travel%'));

COMMENT ON COLUMN portfolio_holdings.fund_category IS
    'Fund this holding belongs to (fund_categories.name); NULL = not set.';

-- migrate:down
ALTER TABLE portfolio_holdings DROP COLUMN IF EXISTS fund_category;
