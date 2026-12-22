-- migrate:up
-- Dip-buy signals for ETFs (2026-12-15).
--
-- * portfolio_ticker_meta gets each ticker's 52-week high, fetched with the
--   live prices (🔄 Fetch Live Prices): the highest daily high of the last
--   year, the day it happened and the day it was fetched.
-- * dip_buy_steps: the owner's ladder. When an ETF's latest price is at least
--   drop_pct below its 52-week high, the page shows that step: "buy buy_pct %
--   of your dip reserve". The deepest step reached wins. No cash is tracked
--   and no $ amount is computed: the owner decides in the broker app.
-- No income, expense, transaction or holding row changes.

ALTER TABLE portfolio_ticker_meta ADD COLUMN IF NOT EXISTS high_52w       NUMERIC(14, 4);
ALTER TABLE portfolio_ticker_meta ADD COLUMN IF NOT EXISTS high_52w_date  DATE;
ALTER TABLE portfolio_ticker_meta ADD COLUMN IF NOT EXISTS high_52w_as_of DATE;

COMMENT ON COLUMN portfolio_ticker_meta.high_52w IS
    '52-week high (highest daily high of the last year, ticker currency), from the live price fetch.';

CREATE TABLE IF NOT EXISTS dip_buy_steps (
    id         SERIAL        PRIMARY KEY,
    drop_pct   NUMERIC(5, 2) NOT NULL UNIQUE,
    buy_pct    NUMERIC(5, 2) NOT NULL,
    created_at TIMESTAMPTZ   NOT NULL DEFAULT now(),
    CONSTRAINT chk_dip_drop_pct CHECK (drop_pct > 0 AND drop_pct < 100),
    CONSTRAINT chk_dip_buy_pct  CHECK (buy_pct > 0 AND buy_pct <= 100)
);

COMMENT ON TABLE dip_buy_steps IS
    'Dip-buy ladder: at drop_pct % below the 52-week high, buy buy_pct % of the dip reserve.';

INSERT INTO dip_buy_steps (drop_pct, buy_pct)
SELECT * FROM (VALUES (8.00, 20.00), (10.00, 25.00), (15.00, 25.00), (20.00, 30.00)) AS v(d, b)
WHERE NOT EXISTS (SELECT 1 FROM dip_buy_steps);

-- migrate:down
DROP TABLE IF EXISTS dip_buy_steps;
ALTER TABLE portfolio_ticker_meta DROP COLUMN IF EXISTS high_52w_as_of;
ALTER TABLE portfolio_ticker_meta DROP COLUMN IF EXISTS high_52w_date;
ALTER TABLE portfolio_ticker_meta DROP COLUMN IF EXISTS high_52w;
