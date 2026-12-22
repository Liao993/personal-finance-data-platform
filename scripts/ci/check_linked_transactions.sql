-- check_linked_transactions.sql — CI check of migration 20261205070000:
-- linked transactions always follow their expense or income (no orphans),
-- keep their ids when edited, and cannot be changed directly.
-- Fake rows in year 2030 only, inside a transaction that is rolled back, so
-- the database is left unchanged.
\set ON_ERROR_STOP on
BEGIN;

-- The seed itself must be healthy.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM linked_transaction_issues) THEN
        RAISE EXCEPTION 'seed has linked-transaction issues: %',
            (SELECT string_agg(source || ' #' || source_id || ': ' || problem, '; ')
             FROM linked_transaction_issues);
    END IF;
END $$;

-- Linked rows of one expense / income as text, e.g. 'Emergency Funds=-80.00@2030-01-10'.
CREATE FUNCTION pg_temp.links(p_col TEXT, p_id INTEGER) RETURNS TEXT AS $$
DECLARE v TEXT;
BEGIN
    EXECUTE format(
        'SELECT string_agg(fund_category || ''='' || amount || ''@'' || date, '','' ORDER BY transaction_id)
         FROM transactions WHERE %I = $1', p_col)
    INTO v USING p_id;
    RETURN COALESCE(v, '');
END;
$$ LANGUAGE plpgsql;

CREATE FUNCTION pg_temp.ids(p_col TEXT, p_id INTEGER) RETURNS INTEGER[] AS $$
DECLARE v INTEGER[];
BEGIN
    EXECUTE format('SELECT array_agg(transaction_id ORDER BY transaction_id) FROM transactions WHERE %I = $1', p_col)
    INTO v USING p_id;
    RETURN COALESCE(v, ARRAY[]::INTEGER[]);
END;
$$ LANGUAGE plpgsql;

CREATE FUNCTION pg_temp.expect(p_step TEXT, p_got TEXT, p_want TEXT) RETURNS VOID AS $$
BEGIN
    IF p_got IS DISTINCT FROM p_want THEN
        RAISE EXCEPTION '%: got "%", expected "%"', p_step, p_got, p_want;
    END IF;
END;
$$ LANGUAGE plpgsql;

-- The statement must fail with the guard's error.
CREATE FUNCTION pg_temp.blocked(p_step TEXT, p_sql TEXT) RETURNS VOID AS $$
BEGIN
    BEGIN
        EXECUTE p_sql;
    EXCEPTION WHEN check_violation THEN
        RETURN;
    END;
    RAISE EXCEPTION '%: was allowed, expected the linked-transaction guard to block it', p_step;
END;
$$ LANGUAGE plpgsql;

CREATE TEMP TABLE ids (name TEXT PRIMARY KEY, val INTEGER);

-- ---------------------------------------------------------------- expense
INSERT INTO expense (date, items, amount, category, source_notes, payment_method,
                     exclude_from_monthly, target_fund_category,
                     split_fund_category_1, split_amount_1)
VALUES ('2030-01-10', 'ci link check', 100.00, 'Others', 'ci-link', 'Cash',
        TRUE, 'Emergency Funds', 'Medium-term Saving', 20.00);
INSERT INTO ids SELECT 'e', id FROM expense WHERE source_notes = 'ci-link';

SELECT pg_temp.expect('new expense with split',
    pg_temp.links('expense_id', (SELECT val FROM ids WHERE name = 'e')),
    'Emergency Funds=-80.00@2030-01-10,Medium-term Saving=-20.00@2030-01-10');
INSERT INTO ids SELECT 'e_first', (pg_temp.ids('expense_id', val))[1] FROM ids WHERE name = 'e';
INSERT INTO ids SELECT 'e_second', (pg_temp.ids('expense_id', val))[2] FROM ids WHERE name = 'e';

-- Date, amount, fund, notes and trip all follow; ids stay the same.
UPDATE expense SET date = '2030-02-03', amount = 150.00,
       target_fund_category = 'Retirement Saving', split_amount_1 = 50.00,
       source_notes = 'ci-link-2', trip = 'CI Trip'
WHERE id = (SELECT val FROM ids WHERE name = 'e');
SELECT pg_temp.expect('edited expense',
    pg_temp.links('expense_id', (SELECT val FROM ids WHERE name = 'e')),
    'Retirement Saving=-100.00@2030-02-03,Medium-term Saving=-50.00@2030-02-03');
SELECT pg_temp.expect('ids kept after edit',
    pg_temp.ids('expense_id', (SELECT val FROM ids WHERE name = 'e'))::text,
    ARRAY[(SELECT val FROM ids WHERE name = 'e_first'),
          (SELECT val FROM ids WHERE name = 'e_second')]::text);
SELECT pg_temp.expect('notes and trip follow',
    (SELECT string_agg(DISTINCT source_notes || '/' || trip, ',') FROM transactions
     WHERE expense_id = (SELECT val FROM ids WHERE name = 'e')),
    'ci-link-2/CI Trip');

-- Split removed: the second row goes, the first keeps its id.
UPDATE expense SET split_fund_category_1 = NULL, split_amount_1 = 0
WHERE id = (SELECT val FROM ids WHERE name = 'e');
SELECT pg_temp.expect('split removed',
    pg_temp.ids('expense_id', (SELECT val FROM ids WHERE name = 'e'))::text,
    ARRAY[(SELECT val FROM ids WHERE name = 'e_first')]::text);
SELECT pg_temp.expect('split removed amount',
    pg_temp.links('expense_id', (SELECT val FROM ids WHERE name = 'e')),
    'Retirement Saving=-150.00@2030-02-03');

-- Direct changes to a linked row are blocked.
SELECT pg_temp.blocked('edit linked withdrawal',
    format('UPDATE transactions SET amount = -1 WHERE transaction_id = %s', (SELECT val FROM ids WHERE name = 'e_first')));
SELECT pg_temp.blocked('unlink withdrawal',
    format('UPDATE transactions SET expense_id = NULL WHERE transaction_id = %s', (SELECT val FROM ids WHERE name = 'e_first')));
SELECT pg_temp.blocked('delete linked withdrawal',
    format('DELETE FROM transactions WHERE transaction_id = %s', (SELECT val FROM ids WHERE name = 'e_first')));
SELECT pg_temp.blocked('insert a linked row by hand',
    format($q$INSERT INTO transactions (date, account_name, transaction_type, amount, fund_category, expense_id)
              VALUES ('2030-02-03', 'Main Chequing', 'Withdrawal', -5, 'Emergency Funds', %s)$q$,
           (SELECT val FROM ids WHERE name = 'e')));
SELECT pg_temp.blocked('link an existing row by hand',
    format($q$UPDATE transactions SET expense_id = %s
              WHERE transaction_id = (SELECT min(transaction_id) FROM transactions
                                      WHERE expense_id IS NULL AND income_id IS NULL)$q$,
           (SELECT val FROM ids WHERE name = 'e')));

-- A list rename may change linked rows for its own transaction.
SAVEPOINT rename;
SELECT set_config('app.linked_edit', 'on', true);
UPDATE transactions SET fund_category = 'Retirement Saving'
WHERE transaction_id = (SELECT val FROM ids WHERE name = 'e_first');
ROLLBACK TO SAVEPOINT rename;
SELECT set_config('app.linked_edit', 'off', true);

-- Untick: the withdrawal goes. Tick again: it comes back.
UPDATE expense SET exclude_from_monthly = FALSE, target_fund_category = NULL
WHERE id = (SELECT val FROM ids WHERE name = 'e');
SELECT pg_temp.expect('unticked',
    pg_temp.links('expense_id', (SELECT val FROM ids WHERE name = 'e')), '');
UPDATE expense SET exclude_from_monthly = TRUE, target_fund_category = 'Emergency Funds'
WHERE id = (SELECT val FROM ids WHERE name = 'e');
SELECT pg_temp.expect('ticked again',
    pg_temp.links('expense_id', (SELECT val FROM ids WHERE name = 'e')),
    'Emergency Funds=-150.00@2030-02-03');

-- An edit that does not touch the link (items) leaves the row alone.
INSERT INTO ids SELECT 'e_again', (pg_temp.ids('expense_id', val))[1] FROM ids WHERE name = 'e';
UPDATE expense SET items = 'ci link check renamed' WHERE id = (SELECT val FROM ids WHERE name = 'e');
SELECT pg_temp.expect('unrelated edit keeps the row',
    pg_temp.ids('expense_id', (SELECT val FROM ids WHERE name = 'e'))::text,
    ARRAY[(SELECT val FROM ids WHERE name = 'e_again')]::text);

-- Delete: no orphan.
DELETE FROM expense WHERE id = (SELECT val FROM ids WHERE name = 'e');
SELECT pg_temp.expect('deleted expense leaves no withdrawal',
    (SELECT count(*)::text FROM transactions WHERE transaction_id IN (SELECT val FROM ids WHERE name LIKE 'e\_%')),
    '0');

-- ---------------------------------------------------------------- income
-- (income.source is a foreign key to the income source list)
INSERT INTO income_sources (name) VALUES ('ci link income') ON CONFLICT (name) DO NOTHING;
INSERT INTO income (date, amount, source, regular, deposit_account,
                    exclude_from_monthly, fund_category)
VALUES ('2030-01-15', 300.00, 'ci link income', FALSE, 'Main Chequing', TRUE, 'Emergency Funds');
INSERT INTO ids SELECT 'i', id FROM income WHERE source = 'ci link income';
INSERT INTO ids SELECT 'i_dep', (pg_temp.ids('income_id', val))[1] FROM ids WHERE name = 'i';
SELECT pg_temp.expect('new excluded income',
    pg_temp.links('income_id', (SELECT val FROM ids WHERE name = 'i')),
    'Emergency Funds=300.00@2030-01-15');

UPDATE income SET date = '2030-02-20', amount = 320.00, fund_category = 'Retirement Saving',
                  deposit_account = 'TFSA Growth'
WHERE id = (SELECT val FROM ids WHERE name = 'i');
SELECT pg_temp.expect('edited income',
    pg_temp.links('income_id', (SELECT val FROM ids WHERE name = 'i')),
    'Retirement Saving=320.00@2030-02-20');
SELECT pg_temp.expect('income deposit keeps its id and follows the account',
    (SELECT transaction_id || '/' || account_name FROM transactions
     WHERE income_id = (SELECT val FROM ids WHERE name = 'i')),
    (SELECT val FROM ids WHERE name = 'i_dep') || '/TFSA Growth');

-- Notes: the deposit carries the income's notes (empty -> 'income deposit – source').
SELECT pg_temp.expect('deposit without income notes',
    (SELECT source_notes FROM transactions WHERE income_id = (SELECT val FROM ids WHERE name = 'i')),
    'income deposit – ci link income');
UPDATE income SET notes = 'ci bonus to TFSA' WHERE id = (SELECT val FROM ids WHERE name = 'i');
SELECT pg_temp.expect('deposit carries the income notes',
    (SELECT source_notes FROM transactions WHERE income_id = (SELECT val FROM ids WHERE name = 'i')),
    'ci bonus to TFSA');
UPDATE income SET notes = 'saved from 2030 01' WHERE id = (SELECT val FROM ids WHERE name = 'i');
SELECT pg_temp.expect('income notes never look like a monthly split',
    (SELECT source_notes FROM transactions WHERE income_id = (SELECT val FROM ids WHERE name = 'i')),
    'income deposit – saved from 2030 01');

SELECT pg_temp.blocked('edit linked deposit',
    format('UPDATE transactions SET amount = 1 WHERE transaction_id = %s', (SELECT val FROM ids WHERE name = 'i_dep')));
SELECT pg_temp.blocked('delete linked deposit',
    format('DELETE FROM transactions WHERE transaction_id = %s', (SELECT val FROM ids WHERE name = 'i_dep')));

-- Counted in monthly saving again: the deposit goes; excluded again: back.
UPDATE income SET exclude_from_monthly = FALSE WHERE id = (SELECT val FROM ids WHERE name = 'i');
SELECT pg_temp.expect('income back in monthly',
    pg_temp.links('income_id', (SELECT val FROM ids WHERE name = 'i')), '');
UPDATE income SET exclude_from_monthly = TRUE WHERE id = (SELECT val FROM ids WHERE name = 'i');
SELECT pg_temp.expect('income excluded again',
    pg_temp.links('income_id', (SELECT val FROM ids WHERE name = 'i')),
    'Retirement Saving=320.00@2030-02-20');

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM linked_transaction_issues) THEN
        RAISE EXCEPTION 'linked-transaction issues after the edits: %',
            (SELECT string_agg(source || ' #' || source_id || ': ' || problem, '; ')
             FROM linked_transaction_issues);
    END IF;
END $$;

DELETE FROM income WHERE id = (SELECT val FROM ids WHERE name = 'i');
SELECT pg_temp.expect('deleted income leaves no deposit',
    (SELECT count(*)::text FROM transactions WHERE income_id = (SELECT val FROM ids WHERE name = 'i')),
    '0');

-- ---------------------------------------------- the issues view finds orphans
SAVEPOINT broken;
SELECT set_config('app.linked_edit', 'on', true);
INSERT INTO expense (date, items, amount, category, source_notes, payment_method,
                     exclude_from_monthly, target_fund_category)
VALUES ('2030-03-01', 'ci broken link', 40.00, 'Others', 'ci-broken', 'Cash', TRUE, 'Emergency Funds');
DELETE FROM transactions WHERE expense_id = (SELECT id FROM expense WHERE source_notes = 'ci-broken');
SELECT pg_temp.expect('issues view reports a missing withdrawal',
    (SELECT problem FROM linked_transaction_issues
     WHERE source = 'expense' AND source_id = (SELECT id FROM expense WHERE source_notes = 'ci-broken')),
    'missing fund withdrawal');
ROLLBACK TO SAVEPOINT broken;

ROLLBACK;
