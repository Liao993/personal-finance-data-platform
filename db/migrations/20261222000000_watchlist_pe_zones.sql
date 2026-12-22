-- migrate:up
-- Watch list + P/E value zones for individual stocks (2026-12-21).
--
-- * watchlist: tickers to get signals for besides the holdings (holdings are
--   always included, never typed twice). A row for a held ticker only adds
--   its settings: the owner's own normal P/E and the "P/E not reliable" tick
--   (cyclical or very volatile earnings: no P/E signal, check by hand).
--   Fund and asset class are optional (used for "under target"); like
--   fund_asset_targets this is a setting, not a record, so it follows a list
--   rename (ON UPDATE CASCADE) and loses the name when the item is deleted.
-- * portfolio_ticker_meta.normal_pe_5y: the stock's 5-year median P/E (each
--   quarter's price / trailing 12-month EPS), from the live price fetch.
-- * Stock value zones reuse dip_buy_steps (asset_type 'Stock'): at least
--   drop_pct % below the normal P/E -> buy buy_pct % of the dip reserve.
--   Defaults 0% (moderate buy) 20%, 10% (buy) 25%, 20% (strong buy) 30%.
--   They REPLACE the old "below your book price" stock steps.
-- * portfolio_settings: pe_wait_above_pct (P/E up to this % above normal =
--   Wait, more = Avoid adding), near_buy_pct ("close to a buy price" list),
--   eps_min_growth_pct now 0 (earnings outlook not getting worse). The old
--   eps_max_pe / eps_max_peg limits are gone (the zones replace them).
-- Advice only: no holding, income, expense or transaction row changes.

CREATE TABLE IF NOT EXISTS watchlist (
    id             SERIAL        PRIMARY KEY,
    ticker         VARCHAR(20)   NOT NULL UNIQUE,
    asset_type     VARCHAR(10)   NOT NULL,
    fund_category  VARCHAR(255),
    asset_class    VARCHAR(255),
    normal_pe      NUMERIC(8, 2),
    pe_unreliable  BOOLEAN       NOT NULL DEFAULT FALSE,
    notes          TEXT,
    is_active      BOOLEAN       NOT NULL DEFAULT TRUE,
    created_at     TIMESTAMPTZ   NOT NULL DEFAULT now(),
    CONSTRAINT chk_watchlist_ticker CHECK (ticker = upper(btrim(ticker)) AND ticker <> ''),
    CONSTRAINT chk_watchlist_asset_type CHECK (asset_type IN ('ETF', 'Stock')),
    CONSTRAINT chk_watchlist_normal_pe CHECK (normal_pe IS NULL OR normal_pe > 0),
    CONSTRAINT fk_watchlist_fund FOREIGN KEY (fund_category)
        REFERENCES fund_categories (name) ON UPDATE CASCADE ON DELETE SET NULL,
    CONSTRAINT fk_watchlist_asset_class FOREIGN KEY (asset_class)
        REFERENCES asset_classes (name) ON UPDATE CASCADE ON DELETE SET NULL
);

COMMENT ON TABLE watchlist IS
    'Tickers to get buy signals for besides the holdings, plus per-ticker P/E settings.';
COMMENT ON COLUMN watchlist.normal_pe IS
    'Owner''s normal P/E for this stock; empty = the fetched 5-year median.';
COMMENT ON COLUMN watchlist.pe_unreliable IS
    'Cyclical or volatile earnings: no P/E signal, check EV/EBITDA or free cash flow by hand.';

ALTER TABLE portfolio_ticker_meta ADD COLUMN IF NOT EXISTS normal_pe_5y NUMERIC(8, 2);
COMMENT ON COLUMN portfolio_ticker_meta.normal_pe_5y IS
    '5-year median P/E (quarterly price / trailing 12-month EPS), from the live price fetch.';

ALTER TABLE dip_buy_steps DROP CONSTRAINT IF EXISTS chk_dip_drop_pct;
ALTER TABLE dip_buy_steps ADD CONSTRAINT chk_dip_drop_pct CHECK (drop_pct >= 0 AND drop_pct < 100);
COMMENT ON COLUMN dip_buy_steps.asset_type IS
    'ETF = drop below the 52-week high; Stock = P/E at least drop_pct % below the normal P/E.';
DELETE FROM dip_buy_steps WHERE asset_type = 'Stock';
INSERT INTO dip_buy_steps (asset_type, drop_pct, buy_pct)
VALUES ('Stock', 0.00, 20.00), ('Stock', 10.00, 25.00), ('Stock', 20.00, 30.00);

DELETE FROM portfolio_settings WHERE name IN ('eps_max_pe', 'eps_max_peg');
UPDATE portfolio_settings SET value = 0.00,
       description = 'Quality gate: yearly EPS growth % (or forward EPS >= trailing) that counts as not getting worse.'
WHERE name = 'eps_min_growth_pct';
INSERT INTO portfolio_settings (name, value, description) VALUES
    ('pe_wait_above_pct', 10.00, 'P/E up to this % above normal = Wait; more = Avoid adding.'),
    ('near_buy_pct',       5.00, 'Price within this % above a buy price = "close to a buy price".')
ON CONFLICT (name) DO NOTHING;

-- migrate:down
DELETE FROM portfolio_settings WHERE name IN ('pe_wait_above_pct', 'near_buy_pct');
UPDATE portfolio_settings SET value = 10.00,
       description = 'EPS rule: yearly EPS growth % that counts as growing.'
WHERE name = 'eps_min_growth_pct';
INSERT INTO portfolio_settings (name, value, description) VALUES
    ('eps_max_pe',  30.00, 'EPS rule: highest P/E that is not too expensive.'),
    ('eps_max_peg',  1.50, 'EPS rule: highest PEG (P/E / growth) that is not too expensive.')
ON CONFLICT (name) DO NOTHING;
DELETE FROM dip_buy_steps WHERE asset_type = 'Stock';
INSERT INTO dip_buy_steps (asset_type, drop_pct, buy_pct)
VALUES ('Stock', 10.00, 25.00), ('Stock', 20.00, 25.00), ('Stock', 30.00, 25.00), ('Stock', 40.00, 25.00);
ALTER TABLE dip_buy_steps DROP CONSTRAINT IF EXISTS chk_dip_drop_pct;
ALTER TABLE dip_buy_steps ADD CONSTRAINT chk_dip_drop_pct CHECK (drop_pct > 0 AND drop_pct < 100);
ALTER TABLE portfolio_ticker_meta DROP COLUMN IF EXISTS normal_pe_5y;
DROP TABLE IF EXISTS watchlist;
