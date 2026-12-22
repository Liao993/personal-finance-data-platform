-- migrate:up
-- Reports now group spending as Housing (the monthly transfer to the house
-- account) and Non-housing (each expense category on its own), with the rules
-- in app/utils/money_rules.py. The old report groups (Daily Expenses,
-- Donation and Gifts, ...) in expense_categories.summary_group are no longer
-- read anywhere, so the column and its Admin field go away. No other column
-- or row changes.
--
-- The dbt view intermediate_expenses_with_summary read this column. Views
-- outside public (dbt's schema) are dropped here and rebuilt by `dbt run`,
-- which ./prod.sh deploy runs after migrating. A view in public that uses the
-- column would stop the migration instead (none does).
DO $$
DECLARE
    v record;
BEGIN
    FOR v IN
        SELECT DISTINCT n.nspname AS view_schema, c.relname AS view_name
        FROM pg_depend d
        JOIN pg_rewrite r ON r.oid = d.objid
        JOIN pg_class c ON c.oid = r.ev_class
        JOIN pg_namespace n ON n.oid = c.relnamespace
        JOIN pg_attribute a ON a.attrelid = d.refobjid AND a.attnum = d.refobjsubid
        WHERE d.classid = 'pg_rewrite'::regclass
          AND d.refobjid = 'public.expense_categories'::regclass
          AND a.attname = 'summary_group'
          AND c.oid <> 'public.expense_categories'::regclass
    LOOP
        IF v.view_schema = 'public' THEN
            RAISE EXCEPTION 'View public.% uses expense_categories.summary_group; update it first.', v.view_name;
        END IF;
        RAISE NOTICE 'Dropping view %.% (dbt run rebuilds it).', v.view_schema, v.view_name;
        EXECUTE format('DROP VIEW IF EXISTS %I.%I CASCADE', v.view_schema, v.view_name);
    END LOOP;
END
$$;

-- Same as before, without the summary group.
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

    RETURN v_added;
END;
$$ LANGUAGE plpgsql;


ALTER TABLE expense_categories DROP COLUMN IF EXISTS summary_group;

-- migrate:down
-- The column comes back with its old defaults; hand-made groups are only in backups.
ALTER TABLE expense_categories
    ADD COLUMN IF NOT EXISTS summary_group VARCHAR(50) NOT NULL DEFAULT 'Daily Expenses';
UPDATE expense_categories SET summary_group = CASE name
    WHEN 'House' THEN 'House'
    WHEN 'Special Savings' THEN 'Special Savings'
    WHEN 'Education' THEN 'Education'
    WHEN 'Traveling' THEN 'Traveling'
    WHEN 'Donation' THEN 'Donation and Gifts'
    WHEN 'Gifts' THEN 'Donation and Gifts'
    ELSE 'Daily Expenses'
END;
