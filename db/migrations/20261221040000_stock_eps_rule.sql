-- migrate:up
-- EPS rule for individual stocks (2026-12-21). ETFs keep the 52-week-high
-- dip steps unchanged.
--
-- * portfolio_ticker_meta gets each stock's earnings figures, fetched from
--   Yahoo Finance with the live prices (🔄 Fetch Live Prices and the daily
--   job): trailing EPS (last 12 months), forward EPS (analysts' next 12
--   months), P/E, PEG and yearly EPS growth %, plus the day they were fetched.
-- * portfolio_settings gets the three limits of the rule (editable on
--   Investment Strategy): a stock is "worth adding" (buy more) when trailing
--   EPS > 0, EPS is growing (forward > trailing, or growth >=
--   eps_min_growth_pct) and it is not too expensive (P/E <= eps_max_pe, or
--   PEG <= eps_max_peg).
-- Advice text only: no holding, income, expense or transaction row changes.

ALTER TABLE portfolio_ticker_meta ADD COLUMN IF NOT EXISTS eps_trailing   NUMERIC(14, 4);
ALTER TABLE portfolio_ticker_meta ADD COLUMN IF NOT EXISTS eps_forward    NUMERIC(14, 4);
ALTER TABLE portfolio_ticker_meta ADD COLUMN IF NOT EXISTS pe_ratio       NUMERIC(12, 2);
ALTER TABLE portfolio_ticker_meta ADD COLUMN IF NOT EXISTS peg_ratio      NUMERIC(12, 2);
ALTER TABLE portfolio_ticker_meta ADD COLUMN IF NOT EXISTS eps_growth_pct NUMERIC(12, 2);
ALTER TABLE portfolio_ticker_meta ADD COLUMN IF NOT EXISTS eps_as_of      DATE;

COMMENT ON COLUMN portfolio_ticker_meta.eps_trailing IS
    'Earnings per share, last 12 months (ticker currency), from the live price fetch. Stocks only.';
COMMENT ON COLUMN portfolio_ticker_meta.eps_forward IS
    'Analysts'' expected EPS for the next 12 months, from the live price fetch. Stocks only.';
COMMENT ON COLUMN portfolio_ticker_meta.eps_growth_pct IS
    'Yearly EPS growth % (latest quarter vs a year earlier), from the live price fetch.';

INSERT INTO portfolio_settings (name, value, description) VALUES
    ('eps_min_growth_pct', 10.00, 'EPS rule: yearly EPS growth % that counts as growing.'),
    ('eps_max_pe',         30.00, 'EPS rule: highest P/E that is not too expensive.'),
    ('eps_max_peg',         1.50, 'EPS rule: highest PEG (P/E / growth) that is not too expensive.')
ON CONFLICT (name) DO NOTHING;

-- migrate:down
DELETE FROM portfolio_settings WHERE name IN ('eps_min_growth_pct', 'eps_max_pe', 'eps_max_peg');
ALTER TABLE portfolio_ticker_meta DROP COLUMN IF EXISTS eps_as_of;
ALTER TABLE portfolio_ticker_meta DROP COLUMN IF EXISTS eps_growth_pct;
ALTER TABLE portfolio_ticker_meta DROP COLUMN IF EXISTS peg_ratio;
ALTER TABLE portfolio_ticker_meta DROP COLUMN IF EXISTS pe_ratio;
ALTER TABLE portfolio_ticker_meta DROP COLUMN IF EXISTS eps_forward;
ALTER TABLE portfolio_ticker_meta DROP COLUMN IF EXISTS eps_trailing;
