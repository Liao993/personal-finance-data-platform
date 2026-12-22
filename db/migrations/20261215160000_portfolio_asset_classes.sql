-- migrate:up
-- Portfolio target allocation by fund (2026-12-15, thread "Redesign
-- portfolio holdings by fund allocation").
--
-- * asset_classes: the owner's investment buckets (Admin list, renamable).
-- * portfolio_holdings.asset_class: the bucket of each holding (pre-filled
--   below where the old ETF/stock category makes it obvious; the rest is set
--   by hand on Portfolio > Manage Holdings).
-- * fund_asset_targets: target % per fund and asset class, by market value.
--   Each fund's targets add up to 100 (checked by the Portfolio page).
-- * asset_type 'Cash': cash in HISA / Notice / trading accounts. Units = the
--   amount, price 1, no live price fetch.
-- * Tickers: trimmed and upper-case, never empty (checked by the database).
-- The old etf_category / stock_category / purpose columns stay (no data is
-- lost); new holdings leave them empty.
-- No income, expense or transaction row changes.

CREATE TABLE IF NOT EXISTS asset_classes (
    id         SERIAL       PRIMARY KEY,
    name       VARCHAR(255) NOT NULL UNIQUE,
    sort_order INTEGER      NOT NULL DEFAULT 1000,
    is_active  BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ  NOT NULL DEFAULT now()
);

COMMENT ON TABLE asset_classes IS
    'Pick-list: investment buckets for portfolio target allocation (Admin list).';

INSERT INTO asset_classes (name, sort_order) VALUES
    ('Global ETF',              10),
    ('US ETF',                  20),
    ('Dividend',                30),
    ('Growth Individual Stock', 40),
    ('Bond ETF',                50),
    ('Trading Capital',         60),
    ('HISA / Cash ETF',         70)
ON CONFLICT (name) DO NOTHING;

ALTER TABLE portfolio_holdings ADD COLUMN IF NOT EXISTS asset_class VARCHAR(255);

ALTER TABLE portfolio_holdings DROP CONSTRAINT IF EXISTS fk_portfolio_holdings_asset_class;
ALTER TABLE portfolio_holdings ADD CONSTRAINT fk_portfolio_holdings_asset_class
    FOREIGN KEY (asset_class) REFERENCES asset_classes (name)
    ON UPDATE CASCADE ON DELETE RESTRICT DEFERRABLE INITIALLY IMMEDIATE;

COMMENT ON COLUMN portfolio_holdings.asset_class IS
    'Asset class of this holding (asset_classes.name); NULL = not set yet.';

-- Pre-fill only the obvious cases from the old fields.
UPDATE portfolio_holdings SET asset_class = CASE
        WHEN purpose = 'Dividend' OR etf_category = 'Dividend'
             OR stock_category = 'Dividend'                   THEN 'Dividend'
        WHEN asset_type = 'Stock'                            THEN 'Growth Individual Stock'
        WHEN etf_category = 'Global'                         THEN 'Global ETF'
        WHEN etf_category = 'US'                             THEN 'US ETF'
        WHEN etf_category = 'Bond' OR purpose = 'Bond'       THEN 'Bond ETF'
    END
WHERE asset_class IS NULL;

-- Cash holdings; the old classification becomes optional.
ALTER TABLE portfolio_holdings DROP CONSTRAINT IF EXISTS chk_asset_type;
ALTER TABLE portfolio_holdings ADD CONSTRAINT chk_asset_type
    CHECK (asset_type IN ('ETF', 'Stock', 'Cash'));
ALTER TABLE portfolio_holdings DROP CONSTRAINT IF EXISTS chk_portfolio_holding_classification;
ALTER TABLE portfolio_holdings ALTER COLUMN purpose DROP NOT NULL;

-- Tickers are stored trimmed and upper-case (the page always saved them so).
UPDATE portfolio_holdings SET ticker = upper(btrim(ticker))
WHERE ticker IS DISTINCT FROM upper(btrim(ticker));
ALTER TABLE portfolio_holdings DROP CONSTRAINT IF EXISTS chk_ticker_clean;
ALTER TABLE portfolio_holdings ADD CONSTRAINT chk_ticker_clean
    CHECK (ticker <> '' AND ticker = upper(btrim(ticker)));

-- Targets are settings, not records: deleting a fund or an asset class
-- deletes its targets; renaming follows through ON UPDATE CASCADE.
CREATE TABLE IF NOT EXISTS fund_asset_targets (
    fund_category VARCHAR(255) NOT NULL
        REFERENCES fund_categories (name) ON UPDATE CASCADE ON DELETE CASCADE,
    asset_class   VARCHAR(255) NOT NULL
        REFERENCES asset_classes (name) ON UPDATE CASCADE ON DELETE CASCADE,
    target_pct    NUMERIC(5, 2) NOT NULL,
    updated_at    TIMESTAMPTZ   NOT NULL DEFAULT now(),
    PRIMARY KEY (fund_category, asset_class),
    CONSTRAINT chk_fund_asset_target_pct CHECK (target_pct > 0 AND target_pct <= 100)
);

COMMENT ON TABLE fund_asset_targets IS
    'Target % of each fund''s portfolio market value per asset class (0% = no row).';

-- migrate:down
DROP TABLE IF EXISTS fund_asset_targets;
ALTER TABLE portfolio_holdings DROP CONSTRAINT IF EXISTS fk_portfolio_holdings_asset_class;
ALTER TABLE portfolio_holdings DROP COLUMN IF EXISTS asset_class;
DROP TABLE IF EXISTS asset_classes;
-- Cash rows and the relaxed checks are not undone (restore a backup instead).
