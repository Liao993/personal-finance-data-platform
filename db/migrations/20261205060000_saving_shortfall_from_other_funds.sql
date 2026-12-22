-- migrate:up
-- Saving never goes below 0: a travel shortfall comes out of the other funds.
--
-- Since 20261205040000, a later change to a saved month's regular income or
-- expenses moves that month's Traveling Funds "saved from YYYY MM" deposit.
-- When the deposit could not absorb a cut, the rest became a Traveling Funds
-- withdrawal. The owner's rule now (2026-12-05):
--
-- When a month's saving goes DOWN, the cut comes off that month's
-- "saved from" deposits in this order, each down to 0 at most:
--   1. Traveling Funds   (role 'travel')
--   2. Medium-term Saving (role 'medium_term')
--   3. Retirement Saving  (role 'retirement')
--   4. Emergency Funds    (role 'emergency')
-- Only if all four are at 0 is the rest an Emergency Funds withdrawal
-- 'saved from YYYY MM - adjustment' (the month spent more than it earned,
-- so the money comes from earlier savings). The house deposit never changes.
-- When it goes UP: adjustment withdrawals shrink first, then the rest goes
-- to the Traveling Funds deposit. The other funds are not topped back up
-- automatically; Rerun Calculation splits the month again.
--
-- Funds are found by role, so renames still work.
--
-- Also adds resync_month_saving(month): a command the owner can run by hand
-- for a month split before the auto-adjust existed. It puts the gap between
-- (income - regular spending) and the month's "saved from" rows through the
-- same rule. Nothing runs it automatically.
--
-- Only functions change; no rows are changed by this migration.

-- Name of the fund with a role, or the built-in name if no fund has it.
CREATE OR REPLACE FUNCTION fund_name_for_role(p_role TEXT, p_default TEXT)
RETURNS TEXT AS $$
    SELECT COALESCE(
        (SELECT name FROM fund_categories WHERE role = p_role LIMIT 1),
        p_default
    );
$$ LANGUAGE sql STABLE;

CREATE OR REPLACE FUNCTION medium_term_fund_name()
RETURNS TEXT AS $$
    SELECT fund_name_for_role('medium_term', 'Medium-term Saving');
$$ LANGUAGE sql STABLE;


-- Change a month's saving split by p_change (positive = more saving).
CREATE OR REPLACE FUNCTION adjust_travel_saving(p_month DATE, p_change NUMERIC)
RETURNS VOID AS $$
DECLARE
    v_start     DATE := date_trunc('month', p_month)::date;
    v_end       DATE := (date_trunc('month', p_month) + INTERVAL '1 month')::date;
    v_note      TEXT := 'saved from ' || to_char(p_month, 'YYYY MM');
    v_travel    TEXT := travel_fund_name();
    -- Funds that give up their deposit, in order, after travel.
    v_order     TEXT[] := ARRAY[
        medium_term_fund_name(),
        fund_name_for_role('retirement', 'Retirement Saving'),
        fund_name_for_role('emergency', 'Emergency Funds')
    ];
    v_last      TEXT := fund_name_for_role('emergency', 'Emergency Funds');
    v_fund      TEXT;
    v_ref_date  DATE;
    v_account   VARCHAR(255);
    v_dep_id    INTEGER;
    v_dep_amt   NUMERIC(10, 2);
    v_id        INTEGER;
    v_amt       NUMERIC(10, 2);
    v_adjusted  NUMERIC(10, 2);
    v_new       NUMERIC(10, 2);
    v_short     NUMERIC(10, 2);
    v_cut       NUMERIC(10, 2);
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
    ORDER BY (t.fund_category = v_travel) DESC,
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
      AND t.fund_category = v_travel
    ORDER BY t.transaction_id DESC
    LIMIT 1
    FOR UPDATE;

    IF NOT FOUND THEN
        v_dep_id := NULL;
        v_dep_amt := 0;
    END IF;

    -- Earlier adjustment withdrawals of these funds (stored negative).
    SELECT COALESCE(SUM(t.amount), 0)
    INTO v_adjusted
    FROM transactions t
    WHERE t.date >= v_start AND t.date < v_end
      AND t.transaction_type = 'Withdrawal'
      AND t.source_notes = v_note || ' - adjustment'
      AND t.expense_id IS NULL
      AND t.fund_category = ANY (v_travel || v_order);

    DELETE FROM transactions t
    WHERE t.date >= v_start AND t.date < v_end
      AND t.transaction_type = 'Withdrawal'
      AND t.source_notes = v_note || ' - adjustment'
      AND t.expense_id IS NULL
      AND t.fund_category = ANY (v_travel || v_order);

    v_new := v_dep_amt + v_adjusted + p_change;

    -- 1. Travel deposit takes the change, never below 0.
    IF v_dep_id IS NOT NULL THEN
        UPDATE transactions
        SET amount = GREATEST(v_new, 0)
        WHERE transaction_id = v_dep_id;
    ELSIF v_new > 0 THEN
        INSERT INTO transactions (date, account_name, transaction_type, amount,
                                  fund_category, source_notes)
        VALUES (v_ref_date, v_account, 'Deposit', v_new, v_travel, v_note);
    END IF;

    IF v_new >= 0 THEN
        RETURN;
    END IF;

    -- 2. The rest comes off the other funds' deposits, in order, to 0.
    v_short := -v_new;

    FOREACH v_fund IN ARRAY v_order LOOP
        EXIT WHEN v_short <= 0;

        SELECT t.transaction_id, t.amount
        INTO v_id, v_amt
        FROM transactions t
        WHERE t.date >= v_start AND t.date < v_end
          AND t.transaction_type = 'Deposit'
          AND t.source_notes LIKE 'saved from%'
          AND t.expense_id IS NULL
          AND t.fund_category = v_fund
        ORDER BY t.transaction_id DESC
        LIMIT 1
        FOR UPDATE;

        IF FOUND AND v_amt > 0 THEN
            v_cut := LEAST(v_short, v_amt);
            UPDATE transactions
            SET amount = v_amt - v_cut
            WHERE transaction_id = v_id;
            v_short := v_short - v_cut;
        END IF;
    END LOOP;

    -- 3. Still short: the money comes from earlier emergency savings.
    IF v_short > 0 THEN
        INSERT INTO transactions (date, account_name, transaction_type, amount,
                                  fund_category, source_notes)
        VALUES (v_ref_date, v_account, 'Withdrawal', -v_short, v_last,
                v_note || ' - adjustment');
    END IF;
END;
$$ LANGUAGE plpgsql;


-- One-off fix for a month split before the auto-adjust existed.
-- Puts (income - regular spending) - (the month's "saved from" rows) through
-- adjust_travel_saving and returns that change. Run by hand only, e.g.
--   SELECT resync_month_saving(DATE '2025-03-01');
CREATE OR REPLACE FUNCTION resync_month_saving(p_month DATE)
RETURNS NUMERIC AS $$
DECLARE
    v_start   DATE := date_trunc('month', p_month)::date;
    v_end     DATE := (date_trunc('month', p_month) + INTERVAL '1 month')::date;
    v_income  NUMERIC(12, 2);
    v_spend   NUMERIC(12, 2);
    v_saved   NUMERIC(12, 2);
    v_gap     NUMERIC(12, 2);
BEGIN
    SELECT COALESCE(SUM(amount), 0) INTO v_income
    FROM income
    WHERE date >= v_start AND date < v_end
      AND exclude_from_monthly = FALSE;

    SELECT COALESCE(SUM(amount), 0) INTO v_spend
    FROM expense
    WHERE date >= v_start AND date < v_end
      AND expense_counts_in_monthly_saving(exclude_from_monthly, category,
                                           house_category);

    -- Deposits count as stored (a negative deposit lowers the total);
    -- adjustment withdrawals are stored negative.
    SELECT COALESCE(SUM(CASE WHEN transaction_type = 'Deposit' THEN amount
                             ELSE -ABS(amount) END), 0)
    INTO v_saved
    FROM transactions
    WHERE date >= v_start AND date < v_end
      AND source_notes LIKE 'saved from%'
      AND expense_id IS NULL
      AND fund_transfer = FALSE;

    v_gap := (v_income - v_spend) - v_saved;
    PERFORM adjust_travel_saving(v_start, v_gap);
    RETURN v_gap;
END;
$$ LANGUAGE plpgsql;

-- migrate:down
-- No automatic undo. Restore a backup instead.
