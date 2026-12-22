-- migrate:up
-- Real links between records and pick-lists, by name (2026-12-14, thread
-- "Clean up database before dbt stage 4").
--
-- Records keep storing the list item's NAME (expense.category = 'Groceries');
-- the app and dbt read them the same way as before. New: a foreign key on
-- each name column, so the database itself
--   * refuses a name that is not in its list (no more typo orphans from
--     pgAdmin or a script),
--   * renames every record when a list item is renamed (ON UPDATE CASCADE),
--   * refuses to delete a list item still in use (ON DELETE RESTRICT; Admin's
--     delete already moves the records to another item first).
--
-- The keys are checked at once, as usual; they are DEFERRABLE only so the
-- dev seed can load sample rows before their lists (SET CONSTRAINTS ALL
-- DEFERRED, checked at its COMMIT).
--
-- Before each key is added, any name the records use that is missing from
-- its list is added to the list as a HIDDEN item (exactly as written, so no
-- record changes). Run sql/queries/15_orphan_names.sql first to see them.
-- No income, expense or transaction row changes.

DO $$
DECLARE
    v_link   RECORD;
    v_name   TEXT;
BEGIN
    FOR v_link IN
        SELECT * FROM (VALUES
            ('expense',            'category',             'expense_categories'),
            ('merchant_rules',     'category',             'expense_categories'),
            ('store_group_rules',  'category',             'expense_categories'),
            ('expense',            'traveling_category',   'travel_categories'),
            ('store_group_rules',  'travel_category',      'travel_categories'),
            ('expense',            'payment_method',       'payment_methods'),
            ('transactions',       'fund_category',        'fund_categories'),
            ('income',             'fund_category',        'fund_categories'),
            ('expense',            'target_fund_category', 'fund_categories'),
            ('expense',            'split_fund_category_1','fund_categories'),
            ('portfolio_holdings', 'fund_category',        'fund_categories'),
            ('transactions',       'account_name',         'accounts'),
            ('transactions',       'transfer_to_account',  'accounts'),
            ('income',             'deposit_account',      'accounts'),
            ('portfolio_holdings', 'account_name',         'accounts'),
            ('income',             'source',               'income_sources'),
            ('income',             'payer',                'income_payers')
        ) AS l(child, col, parent)
    LOOP
        -- Names in use but missing from the list: add them, hidden.
        EXECUTE format(
            'INSERT INTO %I (name, is_active)
             SELECT DISTINCT c.%I, FALSE FROM %I c
             WHERE c.%I IS NOT NULL
             ON CONFLICT (name) DO NOTHING',
            v_link.parent, v_link.col, v_link.child, v_link.col);

        v_name := 'fk_' || v_link.child || '_' || v_link.col;
        EXECUTE format('ALTER TABLE %I DROP CONSTRAINT IF EXISTS %I',
                       v_link.child, v_name);
        EXECUTE format(
            'ALTER TABLE %I ADD CONSTRAINT %I FOREIGN KEY (%I)
             REFERENCES %I (name) ON UPDATE CASCADE ON DELETE RESTRICT
             DEFERRABLE INITIALLY IMMEDIATE',
            v_link.child, v_name, v_link.col, v_link.parent);
    END LOOP;
END
$$;

-- migrate:down
-- ALTER TABLE <child> DROP CONSTRAINT fk_<child>_<column> for each link above.
