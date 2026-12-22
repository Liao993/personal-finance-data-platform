-- migrate:up
-- Account settings that used to be typed in code or read by position from .env:
--   display_name     short label for the Current Saving summary (was a name map in code)
--   show_in_summary  FALSE hides the account from that summary (was a name set in code)
--   is_house_deposit the account that receives the monthly home deposit
--                    (was "the second name in ACCOUNT_NAMES"); at most one
-- Existing rows are not changed apart from the house-account guess below.

ALTER TABLE accounts
    ADD COLUMN IF NOT EXISTS display_name     VARCHAR(255),
    ADD COLUMN IF NOT EXISTS show_in_summary  BOOLEAN NOT NULL DEFAULT TRUE,
    ADD COLUMN IF NOT EXISTS is_house_deposit BOOLEAN NOT NULL DEFAULT FALSE;

CREATE UNIQUE INDEX IF NOT EXISTS one_house_deposit_account
    ON accounts (is_house_deposit) WHERE is_house_deposit;

-- Guess the house account for databases that have none: the account that
-- received the most "House" fund deposits, other than the spending account.
-- If nothing is clear none is set, and the monthly saving page says so.
DO $$
DECLARE
    v_name TEXT;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM accounts WHERE is_house_deposit) THEN
        SELECT a.name INTO v_name
        FROM transactions t
        JOIN accounts a ON a.name = t.account_name AND a.is_active
        WHERE t.fund_category = 'House'
          AND t.transaction_type = 'Deposit'
          AND NOT a.is_default_spending
        GROUP BY a.name
        ORDER BY count(*) DESC, a.name
        LIMIT 1;
        IF v_name IS NOT NULL THEN
            UPDATE accounts SET is_house_deposit = TRUE WHERE name = v_name;
        END IF;
    END IF;
END $$;

-- migrate:down
-- No automatic undo. Restore a backup instead.
