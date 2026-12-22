-- migrate:up
-- Income payer (Stage 2a): Source says what kind of money it is (Salary,
-- Dividend ...), Payer says who paid it (Company A, Bank A, Stock XYZ ...).
--
-- 1. New list income_payers, edited on Admin > Categories & accounts >
--    Income payers. Each payer has defaults that Earning Input fills in when
--    you pick it: a source, the "exclude from monthly" tick and the fund.
--    Starts empty: you add your own payers.
-- 2. New nullable column income.payer (text, like income.source). Add only:
--    no existing income row changes; old rows show "(not set)" until you
--    fill them in Admin.
-- 3. sync_reference_lists() also adds payers found in the data.
-- Safe to run more than once.

CREATE TABLE IF NOT EXISTS income_payers (
    id              SERIAL       PRIMARY KEY,
    name            VARCHAR(255) NOT NULL UNIQUE,
    default_source  VARCHAR(255),
    default_exclude BOOLEAN      NOT NULL DEFAULT FALSE,
    default_fund    VARCHAR(255),
    sort_order      INTEGER      NOT NULL DEFAULT 1000,
    is_active       BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT now()
);

ALTER TABLE income ADD COLUMN IF NOT EXISTS payer VARCHAR(255);

-- Same as before, plus income payers.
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

    INSERT INTO income_payers (name)
    SELECT DISTINCT btrim(payer)
    FROM income
    WHERE btrim(coalesce(payer, '')) <> ''
    ON CONFLICT (name) DO NOTHING;
    GET DIAGNOSTICS v_count = ROW_COUNT;
    v_added := v_added + v_count;

    RETURN v_added;
END;
$$ LANGUAGE plpgsql;

SELECT sync_reference_lists();

-- migrate:down
-- No automatic undo (no income row changed). On dev: ALTER TABLE income DROP
-- COLUMN payer; DROP TABLE income_payers; re-create sync_reference_lists()
-- from 20261210120000.
