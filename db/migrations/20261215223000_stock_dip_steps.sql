-- migrate:up
-- Dip-buy steps for individual stocks + a size cap (2026-12-15).
--
-- * dip_buy_steps gets asset_type: 'ETF' steps compare the price with the
--   52-week high (as before); 'Stock' steps compare it with the owner's
--   average book price (growth stocks bought cheaper than you paid).
--   Existing rows are ETF steps. Default stock ladder (editable on the page):
--   10% / 20% / 30% / 40% below book -> buy 25% of the dip reserve each.
-- * portfolio_settings: named numbers for the page. stock_max_pct_of_fund =
--   a stock worth more than this % of its fund shows "Over cap: don't add"
--   instead of a buy step (default 5%).
-- Advice text only: no holding, income, expense or transaction row changes.

ALTER TABLE dip_buy_steps ADD COLUMN IF NOT EXISTS asset_type VARCHAR(10) NOT NULL DEFAULT 'ETF';
ALTER TABLE dip_buy_steps DROP CONSTRAINT IF EXISTS chk_dip_asset_type;
ALTER TABLE dip_buy_steps ADD CONSTRAINT chk_dip_asset_type CHECK (asset_type IN ('ETF', 'Stock'));
ALTER TABLE dip_buy_steps DROP CONSTRAINT IF EXISTS dip_buy_steps_drop_pct_key;
ALTER TABLE dip_buy_steps DROP CONSTRAINT IF EXISTS uq_dip_type_drop;
ALTER TABLE dip_buy_steps ADD CONSTRAINT uq_dip_type_drop UNIQUE (asset_type, drop_pct);

COMMENT ON COLUMN dip_buy_steps.asset_type IS
    'ETF = drop below the 52-week high; Stock = drop below the average book price.';

INSERT INTO dip_buy_steps (asset_type, drop_pct, buy_pct)
SELECT 'Stock', d, b
FROM (VALUES (10.00, 25.00), (20.00, 25.00), (30.00, 25.00), (40.00, 25.00)) AS v(d, b)
WHERE NOT EXISTS (SELECT 1 FROM dip_buy_steps WHERE asset_type = 'Stock');

CREATE TABLE IF NOT EXISTS portfolio_settings (
    name        VARCHAR(50)   PRIMARY KEY,
    value       NUMERIC(8, 2) NOT NULL,
    description TEXT
);

COMMENT ON TABLE portfolio_settings IS 'Named numbers for the Investment Portfolio page.';

INSERT INTO portfolio_settings (name, value, description)
VALUES ('stock_max_pct_of_fund', 5.00,
        'A single stock above this % of its fund: no buy step, "Over cap: don''t add".')
ON CONFLICT (name) DO NOTHING;

-- migrate:down
DROP TABLE IF EXISTS portfolio_settings;
DELETE FROM dip_buy_steps WHERE asset_type = 'Stock';
ALTER TABLE dip_buy_steps DROP CONSTRAINT IF EXISTS uq_dip_type_drop;
ALTER TABLE dip_buy_steps DROP CONSTRAINT IF EXISTS chk_dip_asset_type;
ALTER TABLE dip_buy_steps DROP COLUMN IF EXISTS asset_type;
ALTER TABLE dip_buy_steps ADD CONSTRAINT dip_buy_steps_drop_pct_key UNIQUE (drop_pct);
