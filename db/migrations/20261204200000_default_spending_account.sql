-- migrate:up
-- Fund-paid expenses create their withdrawal under the account marked
-- accounts.is_default_spending. Before this, the trigger always wrote the fixed
-- text 'Main Chequing', which does not exist on a database whose real chequing
-- account has another name.
--
-- 1. Pick the default spending account for databases that have none yet:
--    the only account whose name contains "chequing", else the account most
--    used as an income deposit account. If neither is clear, none is set and
--    the owner marks one (the trigger then stops with a clear message instead
--    of writing a wrong name).
-- 2. Replace the trigger function so it reads that account.
-- Existing transaction rows are not changed.

DO $$
DECLARE
    v_name TEXT;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM accounts WHERE is_default_spending) THEN
        IF (SELECT count(*) FROM accounts
            WHERE is_active AND name ILIKE '%chequing%') = 1 THEN
            SELECT name INTO v_name FROM accounts
            WHERE is_active AND name ILIKE '%chequing%';
        ELSE
            SELECT a.name INTO v_name
            FROM income i
            JOIN accounts a ON a.name = btrim(i.deposit_account) AND a.is_active
            GROUP BY a.name
            ORDER BY count(*) DESC, a.name
            LIMIT 1;
        END IF;
        IF v_name IS NOT NULL THEN
            UPDATE accounts SET is_default_spending = TRUE WHERE name = v_name;
        END IF;
    END IF;
END $$;

CREATE OR REPLACE FUNCTION default_spending_account()
RETURNS VARCHAR AS $$
DECLARE
    v_name VARCHAR(255);
BEGIN
    SELECT name INTO v_name
    FROM accounts
    WHERE is_default_spending AND is_active;
    IF v_name IS NULL THEN
        RAISE EXCEPTION
            'No default spending account is set. Mark one account as the default spending account (accounts.is_default_spending).';
    END IF;
    RETURN v_name;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION automate_expense_transactions()
RETURNS TRIGGER AS $$
DECLARE
    v_my_share     NUMERIC(10, 2);
    v_secondary    NUMERIC(10, 2);
    v_account      VARCHAR(255);
BEGIN
    IF NEW.exclude_from_monthly = TRUE THEN
        v_account := default_spending_account();
        v_secondary := CASE
            WHEN NEW.split_fund_category_1 IS NOT NULL
                THEN LEAST(COALESCE(NEW.split_amount_1, 0.00), NEW.amount)
            ELSE 0.00
        END;
        v_my_share := NEW.amount - v_secondary;

        IF v_my_share > 0 THEN
            INSERT INTO transactions (
                date, account_name, transaction_type, amount,
                fund_category, source_notes, expense_id, trip
            ) VALUES (
                NEW.date, v_account, 'Withdrawal', -v_my_share,
                NEW.target_fund_category, NEW.source_notes, NEW.id, NEW.trip
            );
        END IF;

        IF v_secondary > 0
           AND NEW.split_fund_category_1 IS NOT NULL THEN
            INSERT INTO transactions (
                date, account_name, transaction_type, amount,
                fund_category, source_notes, expense_id, trip
            ) VALUES (
                NEW.date, v_account, 'Withdrawal', -v_secondary,
                NEW.split_fund_category_1, NEW.source_notes, NEW.id, NEW.trip
            );
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- migrate:down
-- No automatic undo. Restore a backup instead.
