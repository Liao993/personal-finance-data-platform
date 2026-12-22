-- migrate:up
-- Account cash on Investment Portfolio (2026-12-17, thread "Show chequing
-- cash per fund on Portfolio").
--
-- The Portfolio page shows each fund's balance in some bank accounts (e.g.
-- chequing) as a read-only CASH row, worked out live from Current Saving.
-- Nothing is stored as a holding. Three Admin ticks decide what shows:
--   accounts.portfolio_cash        this account's fund balances count as cash
--                                  on Portfolio (Admin > Accounts; owner ticks)
--   fund_categories.is_investment_fund  the fund is invested: it gets CASH
--                                  rows and an Investment Strategy (Admin >
--                                  Funds; on for savings funds, off for House
--                                  and Loans out)
--   asset_classes.portfolio_cash   the asset class those rows go in (Portfolio
--                                  > Investment Strategy; one class at most)
-- No income, expense or transaction row changes. No account is ticked here:
-- the owner picks them in Admin (code never guesses from account names).

ALTER TABLE accounts
    ADD COLUMN IF NOT EXISTS portfolio_cash BOOLEAN NOT NULL DEFAULT FALSE;
COMMENT ON COLUMN accounts.portfolio_cash IS
    'TRUE = each fund''s balance in this account shows as a CASH row on Investment Portfolio.';

ALTER TABLE fund_categories
    ADD COLUMN IF NOT EXISTS is_investment_fund BOOLEAN NOT NULL DEFAULT TRUE;
COMMENT ON COLUMN fund_categories.is_investment_fund IS
    'TRUE = an investment fund: on Investment Portfolio (account cash rows, Investment Strategy).';
-- House (money toward the house) and Loans out (money lent) are not invested.
UPDATE fund_categories SET is_investment_fund = FALSE
WHERE fund_type IN ('house', 'loans');

ALTER TABLE asset_classes
    ADD COLUMN IF NOT EXISTS portfolio_cash BOOLEAN NOT NULL DEFAULT FALSE;
COMMENT ON COLUMN asset_classes.portfolio_cash IS
    'TRUE = the asset class of the automatic account-cash rows on Investment Portfolio (one class).';
CREATE UNIQUE INDEX IF NOT EXISTS asset_classes_one_portfolio_cash
    ON asset_classes (portfolio_cash) WHERE portfolio_cash;

-- One-time start: when exactly one asset class has "cash" in its name, it is
-- the cash class. The owner can pick another on Investment Strategy.
UPDATE asset_classes SET portfolio_cash = TRUE
WHERE name ILIKE '%cash%'
  AND (SELECT count(*) FROM asset_classes WHERE name ILIKE '%cash%') = 1;

-- migrate:down
DROP INDEX IF EXISTS asset_classes_one_portfolio_cash;
ALTER TABLE asset_classes DROP COLUMN IF EXISTS portfolio_cash;
ALTER TABLE fund_categories DROP COLUMN IF EXISTS is_investment_fund;
ALTER TABLE accounts DROP COLUMN IF EXISTS portfolio_cash;
