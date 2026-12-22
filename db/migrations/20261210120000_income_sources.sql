-- migrate:up
-- Income sources become a list the owner edits on Admin > Categories &
-- accounts, like expense categories and funds.
--
-- 1. New table income_sources. is_investment marks the sources that are
--    investment returns: income ticked "exclude from monthly" with such a
--    source shows as "Investment" on Home (was a fixed list in the code:
--    Interest Earning, Capital Gain, Investment, Dividend).
-- 2. Filled with the sources the Earning Input form offered, plus every
--    source already used by an income row (shown in the forms, so nothing
--    disappears). income.source keeps its text; no income row changes.
-- 3. sync_reference_lists() also adds income sources found in the data.
-- Safe to run more than once.

CREATE TABLE IF NOT EXISTS income_sources (
    id            SERIAL       PRIMARY KEY,
    name          VARCHAR(255) NOT NULL UNIQUE,
    is_investment BOOLEAN      NOT NULL DEFAULT FALSE,
    sort_order    INTEGER      NOT NULL DEFAULT 1000,
    is_active     BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at    TIMESTAMPTZ  NOT NULL DEFAULT now()
);

INSERT INTO income_sources (name, is_investment, sort_order) VALUES
    ('Salary',                FALSE, 10),
    ('Tax Return',            FALSE, 20),
    ('Side Hustle',           FALSE, 30),
    ('Investment',            TRUE,  40),
    ('Credit Card Cash Back', FALSE, 50),
    ('Interest Earning',      TRUE,  60),
    ('Capital Gain',          TRUE,  70),
    ('Dividend',              TRUE,  80),
    ('Other',                 FALSE, 90)
ON CONFLICT (name) DO NOTHING;

-- Same as before, plus income sources.
CREATE OR REPLACE FUNCTION sync_reference_lists()
RETURNS INTEGER AS $$
DECLARE
    v_added   INTEGER := 0;
    v_count   INTEGER;
BEGIN
    INSERT INTO expense_categories (name, is_active)
    SELECT DISTINCT btrim(category), FALSE
    FROM expense
    WHERE btrim(coalesce(category, '')) <> ''
    ON CONFLICT (name) DO NOTHING;
    GET DIAGNOSTICS v_count = ROW_COUNT;
    v_added := v_added + v_count;

    INSERT INTO travel_categories (name, is_active)
    SELECT DISTINCT btrim(traveling_category), FALSE
    FROM expense
    WHERE btrim(coalesce(traveling_category, '')) <> ''
    ON CONFLICT (name) DO NOTHING;
    GET DIAGNOSTICS v_count = ROW_COUNT;
    v_added := v_added + v_count;

    INSERT INTO accounts (name)
    SELECT DISTINCT btrim(v) FROM (
        SELECT account_name AS v FROM transactions
        UNION ALL SELECT transfer_to_account FROM transactions
        UNION ALL SELECT deposit_account FROM income
        UNION ALL SELECT account_name FROM portfolio_holdings
    ) used
    WHERE btrim(coalesce(v, '')) <> ''
    ON CONFLICT (name) DO NOTHING;
    GET DIAGNOSTICS v_count = ROW_COUNT;
    v_added := v_added + v_count;

    INSERT INTO fund_categories (name)
    SELECT DISTINCT btrim(v) FROM (
        SELECT fund_category AS v FROM transactions
        UNION ALL SELECT fund_category FROM income
        UNION ALL SELECT target_fund_category FROM expense
        UNION ALL SELECT split_fund_category_1 FROM expense
    ) used
    WHERE btrim(coalesce(v, '')) <> ''
    ON CONFLICT (name) DO NOTHING;
    GET DIAGNOSTICS v_count = ROW_COUNT;
    v_added := v_added + v_count;

    INSERT INTO payment_methods (name, statement_parser, sort_order)
    SELECT DISTINCT btrim(payment_method),
           CASE WHEN btrim(payment_method) IN ('Bank_A', 'Bank_B', 'Bank_C')
                THEN btrim(payment_method) END,
           100
    FROM expense
    WHERE btrim(coalesce(payment_method, '')) <> ''
    ON CONFLICT (name) DO NOTHING;
    GET DIAGNOSTICS v_count = ROW_COUNT;
    v_added := v_added + v_count;

    INSERT INTO income_sources (name)
    SELECT DISTINCT btrim(source)
    FROM income
    WHERE btrim(coalesce(source, '')) <> ''
    ON CONFLICT (name) DO NOTHING;
    GET DIAGNOSTICS v_count = ROW_COUNT;
    v_added := v_added + v_count;

    RETURN v_added;
END;
$$ LANGUAGE plpgsql;

SELECT sync_reference_lists();

-- migrate:down
-- No automatic undo (income rows are untouched). On dev: DROP TABLE
-- income_sources and re-create sync_reference_lists() from 20261208000000.
