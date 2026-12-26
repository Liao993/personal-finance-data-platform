-- migrate:up
-- Public rates of the Bank of Canada for AI Chat (2026-12-26): policy rate,
-- prime rate, consumer prices (CPI) and USD to CAD. Filled by
-- `python -m jobs.get_market_data`, which only downloads: the request names the
-- four series and nothing about you. No other table or report changes.

CREATE TABLE bank_of_canada_rates (
    series  VARCHAR(20)     NOT NULL,
    date    DATE            NOT NULL,
    value   NUMERIC(14, 4)  NOT NULL,
    PRIMARY KEY (series, date),
    CONSTRAINT chk_bank_of_canada_series CHECK (series IN ('policy_rate', 'prime_rate', 'cpi', 'usd_cad'))
);
COMMENT ON TABLE bank_of_canada_rates IS
    'Public rates of the Bank of Canada (Valet API), one row per series and date.';

-- migrate:down
DROP TABLE IF EXISTS bank_of_canada_rates;
