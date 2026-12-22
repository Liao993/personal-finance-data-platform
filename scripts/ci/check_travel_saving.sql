-- check_travel_saving.sql — CI check of the saving auto-adjust triggers
-- (migrations 20261205040000, 20261205060000 and 20261213180000): changes go
-- to the flex fund (#1 in Admin's Adjust order, default travel); below 0 the
-- rest comes off the other deposits in Adjust order (default medium-term,
-- retirement, emergency), then becomes a cover-fund adjustment withdrawal.
-- Fake rows in year 2030 only, inside a transaction that is rolled back, so
-- the database is left unchanged.
\set ON_ERROR_STOP on
BEGIN;

-- Income sources used below (the source is a foreign key to this list).
INSERT INTO income_sources (name) VALUES
    ('ci-travel income'), ('ci-travel income 2'), ('ci-resync income')
ON CONFLICT (name) DO NOTHING;

CREATE FUNCTION pg_temp.dep(p_month DATE, p_fund TEXT) RETURNS NUMERIC AS $$
    SELECT COALESCE(SUM(amount), 0) FROM transactions
    WHERE date_trunc('month', date) = date_trunc('month', p_month)
      AND source_notes LIKE 'saved from%' AND expense_id IS NULL
      AND transaction_type = 'Deposit' AND fund_category = p_fund;
$$ LANGUAGE sql;

-- Expected travel, medium-term, retirement and emergency deposits and the
-- adjustment withdrawals; p_house must never change.
CREATE FUNCTION pg_temp.check(p_step TEXT, p_month DATE, p_travel NUMERIC,
                              p_medium NUMERIC, p_retire NUMERIC, p_emerg NUMERIC,
                              p_adjust NUMERIC, p_house NUMERIC)
RETURNS VOID AS $$
DECLARE
    v_got NUMERIC[]; v_want NUMERIC[];
BEGIN
    v_got := ARRAY[
        pg_temp.dep(p_month, travel_fund_name()),
        pg_temp.dep(p_month, medium_term_fund_name()),
        pg_temp.dep(p_month, fund_name_for_role('retirement', 'Retirement Saving')),
        pg_temp.dep(p_month, fund_name_for_role('emergency', 'Emergency Funds')),
        (SELECT COALESCE(SUM(amount), 0) FROM transactions
         WHERE date_trunc('month', date) = date_trunc('month', p_month)
           AND source_notes LIKE 'saved from%' AND expense_id IS NULL
           AND transaction_type = 'Withdrawal'),
        pg_temp.dep(p_month, 'House')];
    v_want := ARRAY[p_travel, p_medium, p_retire, p_emerg, p_adjust, p_house];
    IF v_got <> v_want THEN
        RAISE EXCEPTION '%: travel, medium, retirement, emergency, adjustment, house = % (expected %)',
            p_step, v_got, v_want;
    END IF;
END;
$$ LANGUAGE plpgsql;

-- January 2030 is already split: travel 100, medium-term 50, retirement 30,
-- emergency 20, house 100.
INSERT INTO transactions (date, account_name, transaction_type, amount, fund_category, source_notes) VALUES
    ('2030-01-28', 'Main Chequing', 'Deposit', 100.00, travel_fund_name(),      'saved from 2030 01'),
    ('2030-01-28', 'Main Chequing', 'Deposit',  50.00, medium_term_fund_name(), 'saved from 2030 01'),
    ('2030-01-28', 'Main Chequing', 'Deposit',  30.00, 'Retirement Saving',     'saved from 2030 01'),
    ('2030-01-28', 'Main Chequing', 'Deposit',  20.00, 'Emergency Funds',       'saved from 2030 01'),
    ('2030-01-28', 'Home Reserve',  'Deposit', 100.00, 'House',                 'saved from 2030 01'),
    -- February 2030 is split too, into retirement only.
    ('2030-02-28', 'Main Chequing', 'Deposit', 1000.00, 'Retirement Saving', 'saved from 2030 02');

INSERT INTO expense (date, items, amount, category, source_notes, payment_method)
VALUES ('2030-01-10', 'ci travel check', 30.00, 'Grocery', 'ci-travel', 'Cash');
SELECT pg_temp.check('new expense', '2030-01-01', 70, 50, 30, 20, 0, 100);

UPDATE expense SET amount = 50.00 WHERE source_notes = 'ci-travel';
SELECT pg_temp.check('bigger expense', '2030-01-01', 50, 50, 30, 20, 0, 100);

-- Travel stops at 0; the rest comes off medium-term.
UPDATE expense SET amount = 130.00 WHERE source_notes = 'ci-travel';
SELECT pg_temp.check('travel at zero, medium-term pays', '2030-01-01', 0, 20, 30, 20, 0, 100);

-- Saving back up: the extra goes to travel.
UPDATE expense SET amount = 110.00 WHERE source_notes = 'ci-travel';
SELECT pg_temp.check('saving back up', '2030-01-01', 20, 20, 30, 20, 0, 100);

-- Then retirement, then emergency, all down to 0.
UPDATE expense SET amount = 200.00 WHERE source_notes = 'ci-travel';
SELECT pg_temp.check('all four at zero', '2030-01-01', 0, 0, 0, 0, 0, 100);

-- All at 0: the rest is an emergency adjustment withdrawal.
UPDATE expense SET amount = 230.00 WHERE source_notes = 'ci-travel';
SELECT pg_temp.check('emergency withdrawal', '2030-01-01', 0, 0, 0, 0, -30, 100);
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM transactions
                   WHERE source_notes = 'saved from 2030 01 - adjustment'
                     AND fund_category = 'Emergency Funds') THEN
        RAISE EXCEPTION 'adjustment withdrawal is not on the emergency fund';
    END IF;
END $$;

UPDATE expense SET amount = 210.00 WHERE source_notes = 'ci-travel';
SELECT pg_temp.check('adjustment shrinks', '2030-01-01', 0, 0, 0, 0, -10, 100);

-- House and fund-paid expenses (also travel paid from the fund) do not count.
INSERT INTO expense (date, items, amount, category, source_notes, payment_method)
VALUES ('2030-01-11', 'ci house', 500.00, 'House', 'ci-skip-2', 'Cash');
INSERT INTO expense (date, items, amount, category, source_notes, payment_method,
                     exclude_from_monthly, target_fund_category)
VALUES ('2030-01-11', 'ci trip', 500.00, 'Traveling', 'ci-skip-1', 'Cash', TRUE, travel_fund_name());
INSERT INTO expense (date, items, amount, category, source_notes, payment_method,
                     exclude_from_monthly, target_fund_category)
VALUES ('2030-01-11', 'ci fund paid', 500.00, 'Grocery', 'ci-skip-3', 'Cash', TRUE, 'Emergency Funds');
SELECT pg_temp.check('ignored expenses', '2030-01-01', 0, 0, 0, 0, -10, 100);

-- Editing a fund-paid expense updates its linked withdrawal, and the saving
-- split stays as it is.
UPDATE expense SET amount = 450.00 WHERE source_notes = 'ci-skip-3';
DO $$
BEGIN
    IF (SELECT SUM(t.amount) FROM transactions t JOIN expense e ON e.id = t.expense_id
        WHERE e.source_notes = 'ci-skip-3' AND t.fund_category = 'Emergency Funds'
          AND t.transaction_type = 'Withdrawal') IS DISTINCT FROM -450.00 THEN
        RAISE EXCEPTION 'linked withdrawal did not follow the new expense amount';
    END IF;
END $$;
SELECT pg_temp.check('fund-paid expense edited', '2030-01-01', 0, 0, 0, 0, -10, 100);
DELETE FROM expense WHERE source_notes = 'ci-skip-3';
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM transactions WHERE source_notes = 'ci-skip-3') THEN
        RAISE EXCEPTION 'linked withdrawal was not deleted with its expense';
    END IF;
END $$;
SELECT pg_temp.check('fund-paid expense deleted', '2030-01-01', 0, 0, 0, 0, -10, 100);

-- Income counts: more income, more saving (the adjustment goes first).
INSERT INTO income (date, amount, source) VALUES ('2030-01-15', 40.00, 'ci-travel income');
SELECT pg_temp.check('new income', '2030-01-01', 30, 0, 0, 0, 0, 100);

DELETE FROM income WHERE source = 'ci-travel income';
SELECT pg_temp.check('income deleted', '2030-01-01', 0, 0, 0, 0, -10, 100);

-- Ticking "fund withdrawal" takes the expense out of monthly saving (the
-- fund pays it), and unticking puts it back.
UPDATE expense SET exclude_from_monthly = TRUE, target_fund_category = 'Emergency Funds'
WHERE source_notes = 'ci-travel';
SELECT pg_temp.check('fund withdrawal ticked', '2030-01-01', 200, 0, 0, 0, 0, 100);
UPDATE expense SET exclude_from_monthly = FALSE, target_fund_category = NULL
WHERE source_notes = 'ci-travel';
SELECT pg_temp.check('fund withdrawal unticked', '2030-01-01', 0, 0, 0, 0, -10, 100);

-- Moving the expense to February fixes both months. February has only a
-- retirement deposit, so its cut comes off retirement.
UPDATE expense SET date = '2030-02-05', amount = 20.00 WHERE source_notes = 'ci-travel';
SELECT pg_temp.check('moved out of January', '2030-01-01', 200, 0, 0, 0, 0, 100);
SELECT pg_temp.check('moved into February', '2030-02-01', 0, 0, 980, 0, 0, 0);

DELETE FROM expense WHERE source_notes = 'ci-travel';
SELECT pg_temp.check('deleted', '2030-02-01', 20, 0, 980, 0, 0, 0);

-- An older travel adjustment withdrawal (before 20261205060000) is folded in.
INSERT INTO transactions (date, account_name, transaction_type, amount, fund_category, source_notes)
VALUES ('2030-02-28', 'Main Chequing', 'Withdrawal', -15.00, travel_fund_name(),
        'saved from 2030 02 - adjustment');
INSERT INTO income (date, amount, source) VALUES ('2030-02-15', 25.00, 'ci-travel income 2');
SELECT pg_temp.check('old travel adjustment folded in', '2030-02-01', 30, 0, 980, 0, 0, 0);

-- A month that was never split is left alone.
INSERT INTO expense (date, items, amount, category, source_notes, payment_method)
VALUES ('2030-03-10', 'ci not split', 30.00, 'Grocery', 'ci-travel-3', 'Cash');
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM transactions WHERE date >= '2030-03-01' AND date < '2030-04-01') THEN
        RAISE EXCEPTION 'a month without saving deposits got transactions';
    END IF;
END $$;

-- resync_month_saving: April 2030 is split (income 1000), then an expense is
-- added while the trigger is off (like edits made before it existed).
INSERT INTO income (date, amount, source) VALUES ('2030-04-01', 1000.00, 'ci-resync income');
INSERT INTO transactions (date, account_name, transaction_type, amount, fund_category, source_notes) VALUES
    ('2030-04-28', 'Main Chequing', 'Deposit', 100.00, travel_fund_name(),      'saved from 2030 04'),
    ('2030-04-28', 'Main Chequing', 'Deposit', 200.00, medium_term_fund_name(), 'saved from 2030 04'),
    ('2030-04-28', 'Main Chequing', 'Deposit', 700.00, 'Retirement Saving',     'saved from 2030 04');
ALTER TABLE expense DISABLE TRIGGER expense_travel_saving_trigger;
INSERT INTO expense (date, items, amount, category, source_notes, payment_method)
VALUES ('2030-04-10', 'ci resync', 250.00, 'Grocery', 'ci-resync', 'Cash');
ALTER TABLE expense ENABLE TRIGGER expense_travel_saving_trigger;
DO $$
BEGIN
    IF resync_month_saving(DATE '2030-04-01') <> -250 THEN
        RAISE EXCEPTION 'resync did not find the 250 gap';
    END IF;
    IF resync_month_saving(DATE '2030-04-15') <> 0 THEN
        RAISE EXCEPTION 'second resync was not a no-op';
    END IF;
END $$;
SELECT pg_temp.check('resynced month', '2030-04-01', 0, 50, 700, 0, 0, 0);

-- Admin's Adjust order decides (2026-12-12): Medium-term #1, Travel #2.
-- May 2030 is split: travel 100, medium-term 50, retirement 30, emergency 20.
UPDATE fund_categories SET adjust_order = NULL WHERE name = travel_fund_name();
UPDATE fund_categories SET adjust_order = 1 WHERE name = medium_term_fund_name();
UPDATE fund_categories SET adjust_order = 2 WHERE name = travel_fund_name();
INSERT INTO transactions (date, account_name, transaction_type, amount, fund_category, source_notes) VALUES
    ('2030-05-28', 'Main Chequing', 'Deposit', 100.00, travel_fund_name(),      'saved from 2030 05'),
    ('2030-05-28', 'Main Chequing', 'Deposit',  50.00, medium_term_fund_name(), 'saved from 2030 05'),
    ('2030-05-28', 'Main Chequing', 'Deposit',  30.00, 'Retirement Saving',     'saved from 2030 05'),
    ('2030-05-28', 'Main Chequing', 'Deposit',  20.00, 'Emergency Funds',       'saved from 2030 05');
INSERT INTO expense (date, items, amount, category, source_notes, payment_method)
VALUES ('2030-05-10', 'ci order', 30.00, 'Grocery', 'ci-order', 'Cash');
SELECT pg_temp.check('medium-term is the flex fund', '2030-05-01', 100, 20, 30, 20, 0, 0);
UPDATE expense SET amount = 120.00 WHERE source_notes = 'ci-order';
SELECT pg_temp.check('then travel, in Adjust order', '2030-05-01', 30, 0, 30, 20, 0, 0);
UPDATE expense SET amount = 60.00 WHERE source_notes = 'ci-order';
SELECT pg_temp.check('saving back up goes to medium-term', '2030-05-01', 30, 60, 30, 20, 0, 0);

ROLLBACK;
