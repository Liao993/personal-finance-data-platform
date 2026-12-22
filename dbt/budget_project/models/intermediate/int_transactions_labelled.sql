-- Each transactions row with its movement_kind (MONEY_RULES.md s.1-s.5).
-- The first matching rule wins, in this order:
--   1. fund transfer        -> the pair's move_type (or unpaired_fund_transfer)
--   2. account transfer     -> account_transfer_out / account_transfer_in
--   3. "saved from" deposit -> housing_monthly_deposit / fund_saving
--   4. Loans out fund       -> loans_out_deposit / loans_out_withdrawal
--   5. other deposits       -> one_time_income_deposit, others_money_in, other_deposit
--   6. withdrawals          -> house_withdrawal, travel_withdrawal,
--                              fund_paid_spending, others_money_out,
--                              emergency_drawdown, unlinked_withdrawal
-- House and Loans out are found by role (fund_name_for_role), like the app.
WITH t AS (
    SELECT * FROM {{ ref('stg_transactions') }}
),
pairs AS (
    SELECT withdrawal_transaction_id AS transaction_id, 'from' AS transfer_side,
           to_fund AS other_fund, move_type
    FROM {{ ref('int_fund_transfer_pairs') }}
    UNION ALL
    SELECT deposit_transaction_id, 'to', from_fund, move_type
    FROM {{ ref('int_fund_transfer_pairs') }}
),
funds AS (
    SELECT * FROM {{ ref('dim_funds') }}
)
SELECT
    t.transaction_id,
    t.transaction_date,
    t.month,
    t.year,
    t.transaction_type,
    t.direction,
    t.amount,
    t.amount_stored,
    t.fund,
    t.account_name,
    t.transfer_to_account,
    t.expense_id,
    t.income_id,
    t.transfer_group_id,
    t.is_others_money,
    t.is_saved_from,
    t.is_saving_adjustment,
    p.transfer_side,
    CASE WHEN p.transfer_side = 'from' THEN t.fund ELSE p.other_fund END AS from_fund,
    CASE WHEN p.transfer_side = 'to'   THEN t.fund ELSE p.other_fund END AS to_fund,
    e.category                                  AS expense_category,
    CASE
        WHEN t.is_fund_transfer THEN COALESCE(p.move_type, 'unpaired_fund_transfer')
        WHEN t.transaction_type = 'Transfer Out' THEN 'account_transfer_out'
        WHEN t.transaction_type = 'Transfer In'  THEN 'account_transfer_in'
        -- "saved from" deposits (the monthly split)
        WHEN t.is_saved_from AND COALESCE(f.is_house_deposit_fund, FALSE)  THEN 'housing_monthly_deposit'
        WHEN t.is_saved_from                                               THEN 'fund_saving'
        WHEN COALESCE(f.is_loans_role_fund, FALSE) AND t.direction = 'in'  THEN 'loans_out_deposit'
        WHEN COALESCE(f.is_loans_role_fund, FALSE)                         THEN 'loans_out_withdrawal'
        -- Other deposits
        WHEN t.direction = 'in' AND t.income_id IS NOT NULL                THEN 'one_time_income_deposit'
        WHEN t.direction = 'in' AND t.is_others_money                      THEN 'others_money_in'
        WHEN t.direction = 'in'                                            THEN 'other_deposit'
        -- Withdrawals
        WHEN COALESCE(f.is_house_deposit_fund, FALSE)                      THEN 'house_withdrawal'
        WHEN t.expense_id IS NOT NULL AND e.category = 'Traveling'         THEN 'travel_withdrawal'
        WHEN t.expense_id IS NOT NULL                                      THEN 'fund_paid_spending'
        WHEN t.is_others_money                                             THEN 'others_money_out'
        WHEN COALESCE(f.is_emergency_role_fund, FALSE)                     THEN 'emergency_drawdown'
        ELSE 'unlinked_withdrawal'
    END                                         AS movement_kind
FROM t
LEFT JOIN pairs AS p ON p.transaction_id = t.transaction_id
LEFT JOIN funds AS f ON f.fund = t.fund
LEFT JOIN {{ ref('stg_expense') }} AS e ON e.expense_id = t.expense_id
