-- migrate:up
-- Clean-up before dbt Stage 4 (2026-12-14, thread "Clean up database
-- before dbt stage 4"). Drops columns and functions nothing uses any more,
-- so dbt only models what the app really reads. No money row changes.
--
--   transactions.prepaid               never read (prepaid = expense ticked
--                                      from Loans out, MONEY_RULES.md)
--   accounts.is_house_deposit          unused since PR 162 (house deposit
--                                      goes to the default spending account)
--   travel_categories.is_upload_hotel / is_upload_other
--                                      PDF upload now leaves the travel
--                                      category for the review table
--   fund_categories.is_house_deposit_fund
--                                      the monthly home deposit goes to the
--                                      House-type fund (only one allowed)
--   income_payers.default_source / default_exclude / default_fund
--                                      payer is only for Salary and Side
--                                      income; you pick the source yourself
--   retirement_account_limits.annual_limit + its compatibility trigger
--                                      kept only for app versions from
--                                      before the rename (Dec 4)
--   automate_expense_transactions(), sync_expense_transactions()
--                                      no trigger calls them since PR 125

-- The house role now follows the fund type, like the other types.
CREATE OR REPLACE FUNCTION fund_name_for_role(p_role TEXT, p_default TEXT)
RETURNS TEXT AS $$
    SELECT COALESCE(
        (SELECT f.name FROM fund_categories f
         WHERE CASE p_role
                 WHEN 'travel'      THEN f.is_trip_fund
                 WHEN 'emergency'   THEN f.is_cover_fund
                 WHEN 'house'       THEN f.fund_type = 'house'
                 WHEN 'retirement'  THEN f.fund_type = 'long_term'
                 WHEN 'medium_term' THEN f.fund_type = 'medium_term'
                 WHEN 'family'     THEN f.fund_type = 'family'
                 WHEN 'loans'       THEN f.fund_type = 'loans'
                 ELSE FALSE
               END
         ORDER BY f.display_order NULLS LAST, f.name
         LIMIT 1),
        p_default
    );
$$ LANGUAGE sql STABLE;

ALTER TABLE transactions DROP COLUMN IF EXISTS prepaid;

DROP INDEX IF EXISTS one_house_deposit_account;
ALTER TABLE accounts DROP COLUMN IF EXISTS is_house_deposit;

DROP INDEX IF EXISTS travel_categories_one_upload_hotel;
DROP INDEX IF EXISTS travel_categories_one_upload_other;
ALTER TABLE travel_categories
    DROP COLUMN IF EXISTS is_upload_hotel,
    DROP COLUMN IF EXISTS is_upload_other;

DROP INDEX IF EXISTS one_house_deposit_fund;
ALTER TABLE fund_categories DROP COLUMN IF EXISTS is_house_deposit_fund;

ALTER TABLE income_payers
    DROP COLUMN IF EXISTS default_source,
    DROP COLUMN IF EXISTS default_exclude,
    DROP COLUMN IF EXISTS default_fund;

DROP TRIGGER IF EXISTS retirement_account_limits_compatibility_trigger
    ON retirement_account_limits;
DROP FUNCTION IF EXISTS sync_retirement_account_limit_compatibility();
ALTER TABLE retirement_account_limits DROP COLUMN IF EXISTS annual_limit;

DROP FUNCTION IF EXISTS automate_expense_transactions();
DROP FUNCTION IF EXISTS sync_expense_transactions();

-- migrate:down
-- Not reversible without data (the dropped ticks and defaults are gone).
-- On dev: rebuild with ./dev.sh reset.
