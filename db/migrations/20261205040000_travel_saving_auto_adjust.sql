-- migrate:up
-- Travel saving absorbs late changes.
--
-- The Monthly Saving Calculation page splits a month's saving into
-- "saved from YYYY MM" deposits, one per fund. Before this change, adding,
-- editing or deleting an expense (or income) in that month afterwards left
-- the split wrong until the month was rerun by hand.
--
-- Now the database keeps the split right on its own: the difference goes to
-- that month's Traveling Funds deposit (found by its fund role 'travel').
-- Retirement, medium-term, emergency and house deposits never change here.
--
-- Rules:
-- * Only rows that count in monthly saving matter, the same rules the page
--   uses: expenses with exclude_from_monthly = FALSE (fund withdrawal not
--   ticked) and not House (category or house_category); income with
--   exclude_from_monthly = FALSE. Travel spending always uses a fund
--   withdrawal, so the Traveling category has no special rule here.
-- * A month without "saved from" deposits is not touched (the page will
--   calculate it fresh).
-- * If travel saving would go below 0, the deposit stays at 0 and the rest
--   is a Traveling Funds withdrawal noted 'saved from YYYY MM - adjustment'.
--   When saving goes back up, that withdrawal shrinks or goes away first.
-- * A row moved to another month adjusts both months.
-- * Rerun Calculation deletes the adjustment withdrawals with the deposits.
--
-- Existing rows are not changed by this migration.

-- Name of the fund with the 'travel' role (old name if no fund has it yet).
CREATE OR REPLACE FUNCTION travel_fund_name()
RETURNS TEXT AS $$
    SELECT COALESCE(
        (SELECT name FROM fund_categories WHERE role = 'travel' LIMIT 1),
        'Traveling Funds'
    );
$$ LANGUAGE sql STABLE;


-- Change a month's travel saving by p_change (positive = more saving).
CREATE OR REPLACE FUNCTION adjust_travel_saving(p_month DATE, p_change NUMERIC)
RETURNS VOID AS $$
DECLARE
    v_start    DATE := date_trunc('month', p_month)::date;
    v_end      DATE := (date_trunc('month', p_month) + INTERVAL '1 month')::date;
    v_note     TEXT := 'saved from ' || to_char(p_month, 'YYYY MM');
    v_fund     TEXT := travel_fund_name();
    v_ref_date DATE;
    v_account  VARCHAR(255);
    v_dep_id   INTEGER;
    v_dep_amt  NUMERIC(10, 2);
    v_adjusted NUMERIC(10, 2);
    v_new      NUMERIC(10, 2);
BEGIN
    IF p_change IS NULL OR p_change = 0 THEN
        RETURN;
    END IF;

    -- Only months that were already split into fund deposits.
    SELECT t.date, t.account_name
    INTO v_ref_date, v_account
    FROM transactions t
    WHERE t.date >= v_start AND t.date < v_end
      AND t.transaction_type = 'Deposit'
      AND t.source_notes LIKE 'saved from%'
      AND t.expense_id IS NULL
    ORDER BY (t.fund_category = v_fund) DESC,
             (t.fund_category = 'House') ASC,
             t.transaction_id
    LIMIT 1;

    IF NOT FOUND THEN
        RETURN;
    END IF;

    -- The month's travel deposit (the newest one if there are several).
    SELECT t.transaction_id, t.amount
    INTO v_dep_id, v_dep_amt
    FROM transactions t
    WHERE t.date >= v_start AND t.date < v_end
      AND t.transaction_type = 'Deposit'
      AND t.source_notes LIKE 'saved from%'
      AND t.expense_id IS NULL
      AND t.fund_category = v_fund
    ORDER BY t.transaction_id DESC
    LIMIT 1
    FOR UPDATE;

    IF NOT FOUND THEN
        v_dep_id := NULL;
        v_dep_amt := 0;
    END IF;

    -- Earlier adjustment withdrawals (stored as negative amounts).
    SELECT COALESCE(SUM(t.amount), 0)
    INTO v_adjusted
    FROM transactions t
    WHERE t.date >= v_start AND t.date < v_end
      AND t.transaction_type = 'Withdrawal'
      AND t.source_notes = v_note || ' - adjustment'
      AND t.expense_id IS NULL
      AND t.fund_category = v_fund;

    DELETE FROM transactions t
    WHERE t.date >= v_start AND t.date < v_end
      AND t.transaction_type = 'Withdrawal'
      AND t.source_notes = v_note || ' - adjustment'
      AND t.expense_id IS NULL
      AND t.fund_category = v_fund;

    v_new := v_dep_amt + v_adjusted + p_change;

    IF v_dep_id IS NOT NULL THEN
        UPDATE transactions
        SET amount = GREATEST(v_new, 0)
        WHERE transaction_id = v_dep_id;
    ELSIF v_new > 0 THEN
        INSERT INTO transactions (date, account_name, transaction_type, amount,
                                  fund_category, source_notes)
        VALUES (v_ref_date, v_account, 'Deposit', v_new, v_fund, v_note);
    END IF;

    IF v_new < 0 THEN
        INSERT INTO transactions (date, account_name, transaction_type, amount,
                                  fund_category, source_notes)
        VALUES (v_ref_date, v_account, 'Withdrawal', v_new, v_fund,
                v_note || ' - adjustment');
    END IF;
END;
$$ LANGUAGE plpgsql;


-- Expenses: same rules as the Monthly Saving Calculation page.
CREATE OR REPLACE FUNCTION expense_counts_in_monthly_saving(
    p_exclude BOOLEAN, p_category TEXT, p_house_category TEXT
)
RETURNS BOOLEAN AS $$
    SELECT COALESCE(
        p_exclude = FALSE
        AND p_category <> 'House'
        AND p_house_category IS NULL,
        FALSE
    );
$$ LANGUAGE sql IMMUTABLE;

CREATE OR REPLACE FUNCTION expense_adjust_travel_saving()
RETURNS TRIGGER AS $$
DECLARE
    v_old NUMERIC(10, 2) := 0;
    v_new NUMERIC(10, 2) := 0;
BEGIN
    IF TG_OP IN ('UPDATE', 'DELETE') AND expense_counts_in_monthly_saving(
           OLD.exclude_from_monthly, OLD.category, OLD.house_category) THEN
        v_old := OLD.amount;
    END IF;
    IF TG_OP IN ('INSERT', 'UPDATE') AND expense_counts_in_monthly_saving(
           NEW.exclude_from_monthly, NEW.category, NEW.house_category) THEN
        v_new := NEW.amount;
    END IF;

    -- Spending more means saving less.
    IF TG_OP = 'UPDATE'
       AND date_trunc('month', OLD.date) = date_trunc('month', NEW.date) THEN
        PERFORM adjust_travel_saving(NEW.date, v_old - v_new);
    ELSE
        IF v_old <> 0 THEN
            PERFORM adjust_travel_saving(OLD.date, v_old);
        END IF;
        IF v_new <> 0 THEN
            PERFORM adjust_travel_saving(NEW.date, -v_new);
        END IF;
    END IF;

    RETURN NULL;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS expense_travel_saving_trigger ON expense;
CREATE TRIGGER expense_travel_saving_trigger
AFTER INSERT OR UPDATE OR DELETE ON expense
FOR EACH ROW EXECUTE FUNCTION expense_adjust_travel_saving();


-- Income: only income that counts in monthly saving.
CREATE OR REPLACE FUNCTION income_adjust_travel_saving()
RETURNS TRIGGER AS $$
DECLARE
    v_old NUMERIC(10, 2) := 0;
    v_new NUMERIC(10, 2) := 0;
BEGIN
    IF TG_OP IN ('UPDATE', 'DELETE') AND OLD.exclude_from_monthly = FALSE THEN
        v_old := OLD.amount;
    END IF;
    IF TG_OP IN ('INSERT', 'UPDATE') AND NEW.exclude_from_monthly = FALSE THEN
        v_new := NEW.amount;
    END IF;

    -- Earning more means saving more.
    IF TG_OP = 'UPDATE'
       AND date_trunc('month', OLD.date) = date_trunc('month', NEW.date) THEN
        PERFORM adjust_travel_saving(NEW.date, v_new - v_old);
    ELSE
        IF v_old <> 0 THEN
            PERFORM adjust_travel_saving(OLD.date, -v_old);
        END IF;
        IF v_new <> 0 THEN
            PERFORM adjust_travel_saving(NEW.date, v_new);
        END IF;
    END IF;

    RETURN NULL;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS income_travel_saving_trigger ON income;
CREATE TRIGGER income_travel_saving_trigger
AFTER INSERT OR UPDATE OR DELETE ON income
FOR EACH ROW EXECUTE FUNCTION income_adjust_travel_saving();

-- migrate:down
-- No automatic undo. Restore a backup instead.
