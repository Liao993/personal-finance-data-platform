-- CI only (fake seed): every movement_kind appears at least once, so the
-- ledger tests cover every rule. The three data-issue kinds (unlinked_withdrawal,
-- move_other, unpaired_fund_transfer) are left out; dbt
-- unit tests cover them. Keep this list in step with MONEY_RULES.md s.2
-- (tests/test_money_rules_sync.py checks it).
{{ config(enabled=(target.name == 'ci')) }}
WITH expected(movement_kind) AS (
    VALUES
        ('monthly_earning'), ('one_time_income'), ('loan_repayment'),
        ('non_housing_spending'), ('travel_spending'), ('house_sheet_cost'),
        ('expense_paid_by_fund'), ('housing_monthly_deposit'), ('fund_saving'),
        ('one_time_income_deposit'), ('others_money_in'), ('other_deposit'),
        ('loans_out_deposit'), ('loans_out_withdrawal'), ('house_withdrawal'),
        ('travel_withdrawal'), ('fund_paid_spending'), ('others_money_out'),
        ('emergency_drawdown'), ('move_between_savings'),
        ('move_into_house'), ('move_out_of_house'), ('move_into_loans'),
        ('move_out_of_loans'), ('account_transfer_out'), ('account_transfer_in')
)
SELECT e.movement_kind AS missing_from_seed
FROM expected AS e
WHERE NOT EXISTS (
    SELECT 1 FROM {{ ref('fct_money_movements') }} AS f
    WHERE f.movement_kind = e.movement_kind
)
