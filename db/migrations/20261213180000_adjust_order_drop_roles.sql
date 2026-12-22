-- migrate:up
-- Later edits and short months follow Admin's Adjust order; fund roles go away.
--
-- 2026-12-12/13: each fund has an Adjust order (1, 2, 3 ...) in Admin.
-- When an expense or income of an already-split month changes:
--   * the month's change goes to the "flex fund" = #1 in Adjust order
--     (default Traveling Funds, as before); its "saved from YYYY MM" deposit
--     grows or shrinks, and is created when saving goes up in a month without one;
--   * when saving goes DOWN below what the flex fund can give, the rest comes
--     off the month's other "saved from" deposits in Adjust order, each to 0
--     (default Medium-term -> Retirement -> Emergency, as before);
--   * still short: one withdrawal "saved from YYYY MM - adjustment" from the
--     Short-month cover fund (Admin picker; default Emergency Funds);
--   * the house deposit fund, House and Loans out types, and funds without
--     an Adjust order are never touched.
-- When it goes UP: adjustment withdrawals shrink first, then the flex fund grows.
-- Past months keep their deposits; only future edits follow a new order.
--
-- Also drops fund_categories.role (fund types and the three pickers replaced
-- it in 20261213120000) and fund_settings_from_roles(), which read it.
-- No rows of money are changed by this migration.

CREATE OR REPLACE FUNCTION adjust_travel_saving(p_month DATE, p_change NUMERIC)
RETURNS VOID AS $$
DECLARE
    v_start     DATE := date_trunc('month', p_month)::date;
    v_end       DATE := (date_trunc('month', p_month) + INTERVAL '1 month')::date;
    v_note      TEXT := 'saved from ' || to_char(p_month, 'YYYY MM');
    v_cover     TEXT := fund_name_for_role('emergency', 'Emergency Funds');
    v_house     TEXT := fund_name_for_role('house', 'House');
    v_flex      TEXT;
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
    LEFT JOIN fund_categories f ON f.name = t.fund_category
    WHERE t.date >= v_start AND t.date < v_end
      AND t.transaction_type = 'Deposit'
      AND t.source_notes LIKE 'saved from%'
      AND t.expense_id IS NULL
    ORDER BY (t.fund_category = v_house) ASC,
             f.adjust_order NULLS LAST,
             t.transaction_id
    LIMIT 1;

    IF NOT FOUND THEN
        RETURN;
    END IF;

    -- The flex fund: #1 in Adjust order (not House or Loans out). A month
    -- without a deposit in it gets one when saving goes up, as before.
    SELECT f.name INTO v_flex
    FROM fund_categories f
    WHERE f.adjust_order IS NOT NULL
      AND f.fund_type NOT IN ('house', 'loans')
      AND f.name <> v_house
    ORDER BY f.adjust_order, f.name
    LIMIT 1;
    v_flex := COALESCE(v_flex, travel_fund_name());

    -- The month's flex deposit (the newest one if there are several).
    SELECT t.transaction_id, t.amount
    INTO v_dep_id, v_dep_amt
    FROM transactions t
    WHERE t.date >= v_start AND t.date < v_end
      AND t.transaction_type = 'Deposit'
      AND t.source_notes LIKE 'saved from%'
      AND t.expense_id IS NULL
      AND t.fund_category = v_flex
    ORDER BY t.transaction_id DESC
    LIMIT 1
    FOR UPDATE;

    IF NOT FOUND THEN
        v_dep_id := NULL;
        v_dep_amt := 0;
    END IF;

    -- Earlier adjustment withdrawals of the month (stored negative). Only
    -- this function and Rerun write them, so every fund's counts.
    SELECT COALESCE(SUM(t.amount), 0)
    INTO v_adjusted
    FROM transactions t
    WHERE t.date >= v_start AND t.date < v_end
      AND t.transaction_type = 'Withdrawal'
      AND t.source_notes = v_note || ' - adjustment'
      AND t.expense_id IS NULL;

    DELETE FROM transactions t
    WHERE t.date >= v_start AND t.date < v_end
      AND t.transaction_type = 'Withdrawal'
      AND t.source_notes = v_note || ' - adjustment'
      AND t.expense_id IS NULL;

    v_new := v_dep_amt + v_adjusted + p_change;

    -- 1. The flex deposit takes the change, never below 0.
    IF v_dep_id IS NOT NULL THEN
        UPDATE transactions
        SET amount = GREATEST(v_new, 0)
        WHERE transaction_id = v_dep_id;
    ELSIF v_new > 0 THEN
        INSERT INTO transactions (date, account_name, transaction_type, amount,
                                  fund_category, source_notes)
        VALUES (v_ref_date, v_account, 'Deposit', v_new, v_flex, v_note);
    END IF;

    IF v_new >= 0 THEN
        RETURN;
    END IF;

    -- 2. The rest comes off the other funds' deposits, in Adjust order, to 0.
    v_short := -v_new;

    FOR v_fund IN
        SELECT f.name
        FROM fund_categories f
        WHERE f.adjust_order IS NOT NULL
          AND f.fund_type NOT IN ('house', 'loans')
          AND f.name <> v_house
          AND f.name <> v_flex
        ORDER BY f.adjust_order, f.name
    LOOP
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

    -- 3. Still short: the money comes from earlier savings in the cover fund.
    IF v_short > 0 THEN
        INSERT INTO transactions (date, account_name, transaction_type, amount,
                                  fund_category, source_notes)
        VALUES (v_ref_date, v_account, 'Withdrawal', -v_short, v_cover,
                v_note || ' - adjustment');
    END IF;
END;
$$ LANGUAGE plpgsql;

-- Roles are replaced by fund types and the Admin pickers.
DROP FUNCTION IF EXISTS fund_settings_from_roles();
DROP INDEX IF EXISTS one_fund_per_role;
ALTER TABLE fund_categories DROP CONSTRAINT IF EXISTS chk_fund_role;
ALTER TABLE fund_categories DROP COLUMN IF EXISTS role;

-- migrate:down
-- No automatic undo. Restore a backup instead.
