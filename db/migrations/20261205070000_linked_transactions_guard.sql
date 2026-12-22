-- migrate:up
-- Linked transactions always follow their expense or income.
--
-- An expense with "fund withdrawal required" (exclude_from_monthly = TRUE)
-- has one or two linked Withdrawal rows (transactions.expense_id). Income
-- with exclude_from_monthly = TRUE has one linked Deposit row
-- (transactions.income_id).
--
-- Before this change the database only copied amount and notes from an
-- edited expense; the app's editor rebuilt the rest, so an edit from
-- anywhere else (a SQL tool, a script) could leave a withdrawal with the
-- wrong date, fund or tick. Now:
--
-- 1. Expense: every insert or edit makes its linked withdrawals match the
--    expense (date, amount, notes, trip, tick, primary and secondary fund).
--    Rows are updated in place, so their ids stay the same; an untick
--    removes them. The account stays what the withdrawal already has (the
--    default spending account for new ones).
-- 2. Income: unchanged, the income trigger already syncs everything.
-- 3. Delete: the foreign keys already delete linked rows with their source.
-- 4. Guard: a linked transaction cannot be inserted, edited, unlinked or
--    deleted directly. Change its expense or income instead. The sync
--    triggers and the cascades are allowed (they run inside a trigger). A
--    list rename that updates every row using a name turns the guard off
--    for its own transaction with set_config('app.linked_edit', 'on', true).
-- 5. View linked_transaction_issues lists any expense or income whose
--    linked rows do not match it (should always be empty). Read-only.
--
-- Existing rows are not changed by this migration.

-- The withdrawals an expense should have: (fund, amount), primary first.
CREATE OR REPLACE FUNCTION expense_withdrawal_plan(p_expense expense)
RETURNS TABLE (fund_category VARCHAR, amount NUMERIC) AS $$
    WITH split AS (
        SELECT CASE WHEN p_expense.split_fund_category_1 IS NOT NULL
                    THEN LEAST(COALESCE(p_expense.split_amount_1, 0), p_expense.amount)
                    ELSE 0 END AS secondary
    )
    SELECT p_expense.target_fund_category, p_expense.amount - split.secondary
    FROM split
    WHERE p_expense.exclude_from_monthly AND p_expense.amount - split.secondary > 0
    UNION ALL
    SELECT p_expense.split_fund_category_1, split.secondary
    FROM split
    WHERE p_expense.exclude_from_monthly AND split.secondary > 0;
$$ LANGUAGE sql STABLE;


CREATE OR REPLACE FUNCTION sync_expense_withdrawals()
RETURNS TRIGGER AS $$
DECLARE
    v_account VARCHAR(255);
    v_ids     INTEGER[];
    v_plan    RECORD;
    v_i       INTEGER := 0;
BEGIN
    IF TG_OP = 'UPDATE'
       AND NEW.date IS NOT DISTINCT FROM OLD.date
       AND NEW.amount IS NOT DISTINCT FROM OLD.amount
       AND NEW.source_notes IS NOT DISTINCT FROM OLD.source_notes
       AND NEW.trip IS NOT DISTINCT FROM OLD.trip
       AND NEW.exclude_from_monthly IS NOT DISTINCT FROM OLD.exclude_from_monthly
       AND NEW.target_fund_category IS NOT DISTINCT FROM OLD.target_fund_category
       AND NEW.split_fund_category_1 IS NOT DISTINCT FROM OLD.split_fund_category_1
       AND NEW.split_amount_1 IS NOT DISTINCT FROM OLD.split_amount_1 THEN
        RETURN NEW;
    END IF;

    SELECT array_agg(transaction_id ORDER BY transaction_id),
           (array_agg(account_name ORDER BY transaction_id))[1]
    INTO v_ids, v_account
    FROM transactions WHERE expense_id = NEW.id;
    v_ids := COALESCE(v_ids, ARRAY[]::INTEGER[]);

    FOR v_plan IN SELECT * FROM expense_withdrawal_plan(NEW) LOOP
        v_i := v_i + 1;
        IF v_i <= cardinality(v_ids) THEN
            UPDATE transactions
            SET date = NEW.date, transaction_type = 'Withdrawal',
                amount = -v_plan.amount, fund_category = v_plan.fund_category,
                source_notes = NEW.source_notes, trip = NEW.trip
            WHERE transaction_id = v_ids[v_i];
        ELSE
            IF v_account IS NULL THEN
                v_account := default_spending_account();
            END IF;
            INSERT INTO transactions (
                date, account_name, transaction_type, amount,
                fund_category, source_notes, expense_id, trip
            ) VALUES (
                NEW.date, v_account, 'Withdrawal', -v_plan.amount,
                v_plan.fund_category, NEW.source_notes, NEW.id, NEW.trip
            );
        END IF;
    END LOOP;

    -- Rows the expense no longer needs (unticked, or the split removed).
    IF cardinality(v_ids) > v_i THEN
        DELETE FROM transactions WHERE transaction_id = ANY (v_ids[v_i + 1:]);
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- The new trigger replaces the insert-only one and the amount/notes sync.
DROP TRIGGER IF EXISTS trigger_automate_expense_transactions ON expense;
DROP TRIGGER IF EXISTS trigger_sync_expense_transactions ON expense;
DROP TRIGGER IF EXISTS expense_withdrawal_sync_trigger ON expense;
CREATE TRIGGER expense_withdrawal_sync_trigger
AFTER INSERT OR UPDATE ON expense
FOR EACH ROW EXECUTE FUNCTION sync_expense_withdrawals();


CREATE OR REPLACE FUNCTION protect_linked_transactions()
RETURNS TRIGGER AS $$
BEGIN
    -- Inside another trigger: the expense/income sync or an ON DELETE CASCADE.
    IF pg_trigger_depth() > 1
       OR current_setting('app.linked_edit', TRUE) = 'on' THEN
        RETURN COALESCE(NEW, OLD);
    END IF;

    IF TG_OP <> 'INSERT' AND (OLD.expense_id IS NOT NULL OR OLD.income_id IS NOT NULL) THEN
        RAISE EXCEPTION
            'Transaction #% is linked to %. Edit or delete that record instead; its linked transaction follows it.',
            OLD.transaction_id,
            CASE WHEN OLD.expense_id IS NOT NULL THEN 'expense #' || OLD.expense_id
                 ELSE 'income #' || OLD.income_id END
            USING ERRCODE = 'check_violation';
    END IF;
    IF TG_OP <> 'DELETE' AND (NEW.expense_id IS NOT NULL OR NEW.income_id IS NOT NULL) THEN
        RAISE EXCEPTION
            'Linked transactions are created by their expense or income. Tick "fund withdrawal" on the expense, or "exclude from monthly" on the income, instead.'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN COALESCE(NEW, OLD);
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS protect_linked_transactions_trigger ON transactions;
CREATE TRIGGER protect_linked_transactions_trigger
BEFORE INSERT OR UPDATE OR DELETE ON transactions
FOR EACH ROW EXECUTE FUNCTION protect_linked_transactions();


-- Every expense or income whose linked rows do not match it. Empty = healthy.
CREATE OR REPLACE VIEW linked_transaction_issues AS
WITH expense_side AS (
    SELECT e.id,
           (SELECT array_agg(p.fund_category::text || '=' || p.amount ORDER BY p.fund_category, p.amount)
            FROM expense_withdrawal_plan(e) p) AS wanted,
           (SELECT array_agg(t.fund_category::text || '=' || -t.amount ORDER BY t.fund_category, -t.amount)
            FROM transactions t WHERE t.expense_id = e.id) AS got,
           (SELECT bool_and(t.date = e.date AND t.transaction_type = 'Withdrawal')
            FROM transactions t WHERE t.expense_id = e.id) AS same_date
    FROM expense e
), income_side AS (
    SELECT i.id, i.exclude_from_monthly,
           count(t.transaction_id) AS n,
           bool_and(t.date = i.date AND t.amount = i.amount
                    AND t.transaction_type = 'Deposit'
                    AND t.fund_category IS NOT DISTINCT FROM i.fund_category
                    AND t.account_name IS NOT DISTINCT FROM i.deposit_account) AS same
    FROM income i LEFT JOIN transactions t ON t.income_id = i.id
    GROUP BY i.id, i.exclude_from_monthly
)
SELECT 'expense'::text AS source, id AS source_id,
       CASE WHEN got IS NULL THEN 'missing fund withdrawal'
            WHEN wanted IS NULL THEN 'withdrawal on an expense without fund withdrawal'
            WHEN wanted <> got THEN 'withdrawal funds or amounts differ'
            ELSE 'withdrawal date differs' END AS problem
FROM expense_side
WHERE wanted IS DISTINCT FROM got OR NOT COALESCE(same_date, TRUE)
UNION ALL
SELECT 'income', id,
       CASE WHEN exclude_from_monthly AND n = 0 THEN 'missing linked deposit'
            WHEN NOT exclude_from_monthly THEN 'deposit on income counted in monthly saving'
            WHEN n > 1 THEN 'more than one linked deposit'
            ELSE 'deposit differs from the income' END
FROM income_side
WHERE (exclude_from_monthly AND (n <> 1 OR NOT same))
   OR (NOT exclude_from_monthly AND n > 0);

-- migrate:down
-- No automatic undo. Restore a backup instead.
