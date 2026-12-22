-- migrate:up
-- Follow-up to the reference tables, before any page reads them.
--
-- 1. expense_categories.is_system: categories written by the house-expense ETL
--    (House). They are valid and shown in reports and filters, but not offered
--    in the entry forms.
-- 2. Category and travel-category values that sync_reference_lists() found in
--    old rows but that are not in the app's own list were added as active. They
--    were never selectable in the forms, so they are added as inactive instead
--    (kept for old rows, hidden from dropdowns). Re-activate one in the
--    settings page (planned) or with an UPDATE.
-- 3. Card names found in old rows sort before the generic payment methods.
-- Existing expense and transaction rows are not changed.

ALTER TABLE expense_categories
    ADD COLUMN IF NOT EXISTS is_system BOOLEAN NOT NULL DEFAULT FALSE;

UPDATE expense_categories SET is_system = TRUE WHERE name = 'House';

-- Rows added by sync_reference_lists() use the default sort_order 1000;
-- every list row from the app's own lists has a lower one (House is 200).
UPDATE expense_categories SET is_active = FALSE WHERE sort_order = 1000;
UPDATE travel_categories  SET is_active = FALSE WHERE sort_order = 1000;
UPDATE payment_methods    SET sort_order = 100   WHERE sort_order = 1000;

CREATE OR REPLACE FUNCTION sync_reference_lists()
RETURNS INTEGER AS $$
DECLARE
    v_added   INTEGER := 0;
    v_count   INTEGER;
BEGIN
    INSERT INTO expense_categories (name, summary_group, is_active)
    SELECT DISTINCT btrim(category),
           CASE btrim(category)
               WHEN 'House' THEN 'House'
               WHEN 'Special Savings' THEN 'Special Savings'
               WHEN 'Education' THEN 'Education'
               WHEN 'Traveling' THEN 'Traveling'
               WHEN 'Donation' THEN 'Donation and Gifts'
               WHEN 'Gifts' THEN 'Donation and Gifts'
               ELSE 'Daily Expenses'
           END,
           FALSE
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

-- migrate:down
-- No automatic undo. Restore a backup instead.
