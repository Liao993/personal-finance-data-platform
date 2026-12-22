-- migrate:up
-- Linked transactions carry the notes typed on their income or expense.
--
-- 1. Income with "exclude from monthly" writes one linked Deposit. Its
--    source_notes used to be 'income deposit – <source>'. Now it is the
--    income's notes; when the notes are empty it stays
--    'income deposit – <source>'. Notes that start with "saved from" get the
--    'income deposit – ' prefix, so the deposit is never mistaken for a
--    monthly saving split.
-- 2. Expense withdrawals already copy the expense's source_notes on every
--    insert or edit (migration 20261205070000). Rows written before that may
--    still hold older notes.
-- 3. Existing linked rows are updated to follow the same rule (only
--    source_notes changes; ids, amounts, dates and funds stay).

CREATE OR REPLACE FUNCTION income_deposit_notes(p_notes TEXT, p_source TEXT)
RETURNS TEXT AS $$
    SELECT CASE
        WHEN NULLIF(btrim(p_notes), '') IS NULL THEN 'income deposit – ' || p_source
        WHEN btrim(p_notes) ILIKE 'saved from%' THEN 'income deposit – ' || btrim(p_notes)
        ELSE btrim(p_notes)
    END;
$$ LANGUAGE sql IMMUTABLE;


CREATE OR REPLACE FUNCTION sync_income_transaction()
RETURNS trigger AS $$
BEGIN
    IF NEW.exclude_from_monthly = TRUE THEN
        UPDATE transactions
        SET date = NEW.date,
            account_name = NEW.deposit_account,
            amount = NEW.amount,
            fund_category = NEW.fund_category,
            source_notes = income_deposit_notes(NEW.notes, NEW.source)
        WHERE income_id = NEW.id;

        IF NOT FOUND THEN
            INSERT INTO transactions (
                date, account_name, transaction_type, amount,
                fund_category, source_notes, income_id
            )
            VALUES (
                NEW.date, NEW.deposit_account, 'Deposit', NEW.amount,
                NEW.fund_category, income_deposit_notes(NEW.notes, NEW.source), NEW.id
            );
        END IF;
    ELSE
        DELETE FROM transactions WHERE income_id = NEW.id;
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;


-- Existing linked rows (the guard trigger allows this one transaction).
SELECT set_config('app.linked_edit', 'on', true);

UPDATE transactions t
SET source_notes = income_deposit_notes(i.notes, i.source)
FROM income i
WHERE t.income_id = i.id
  AND t.source_notes IS DISTINCT FROM income_deposit_notes(i.notes, i.source);

UPDATE transactions t
SET source_notes = e.source_notes
FROM expense e
WHERE t.expense_id = e.id
  AND t.source_notes IS DISTINCT FROM e.source_notes;

-- migrate:down
-- No automatic undo. Restore a backup instead.
