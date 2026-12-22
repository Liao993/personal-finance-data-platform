-- Home (cash-flow Sankey and cards): one row per month x kind x keys.
-- The page adds up the months of the period it shows and builds the flows
-- (modules/cash_flow/flows.py). Rules: MONEY_RULES.md s.5 "Home".
--
-- kind           keys                      what
-- income         source, is_excluded       income; repayments into Loans out left out
-- direct_income  source, fund              deposits of one-time income (not into Loans out)
-- non_housing    -                         regular non-housing spending
-- fund_row       fund, fund_kind           deposits / withdrawals per fund, no fund
--                                          transfers; fund_kind = saved, direct_income,
--                                          other_deposit, repaid (not my money given
--                                          back) or withdrawal
WITH t AS (
    SELECT * FROM {{ ref('stg_transactions') }}
),
loans AS (
    SELECT fund_name_for_role('loans', 'Loans out') AS fund
)
SELECT 'income' AS kind, i.month, i.source::text AS source, i.is_one_time AS is_excluded,
       NULL::text AS fund, NULL::text AS fund_kind, SUM(i.amount) AS amount
FROM {{ ref('stg_income') }} AS i
WHERE NOT EXISTS (SELECT 1 FROM t, loans WHERE t.income_id = i.income_id AND t.fund = loans.fund)
GROUP BY i.month, i.source, i.is_one_time

UNION ALL
SELECT 'direct_income', t.month, i.source, TRUE, t.fund, NULL, SUM(t.amount)
FROM t
JOIN {{ ref('stg_income') }} AS i ON i.income_id = t.income_id
CROSS JOIN loans
WHERE NOT t.is_fund_transfer AND t.transaction_type = 'Deposit' AND NOT t.is_saved_from
  AND COALESCE(t.fund, '') <> loans.fund
GROUP BY t.month, i.source, t.fund

UNION ALL
SELECT 'non_housing', e.month, NULL, NULL, NULL, NULL, SUM(e.amount)
FROM {{ ref('stg_expense') }} AS e
WHERE e.counts_in_monthly_saving
GROUP BY e.month

UNION ALL
SELECT 'fund_row', t.month, NULL, NULL, t.fund,
       CASE
           WHEN t.is_saved_from THEN 'saved'
           WHEN t.transaction_type = 'Deposit' AND t.income_id IS NOT NULL THEN 'direct_income'
           WHEN t.transaction_type = 'Deposit' THEN 'other_deposit'
           -- Giving back money that was not mine (plain withdrawal) is not spending.
           WHEN t.is_others_money THEN 'repaid'
           ELSE 'withdrawal'
       END,
       SUM(t.amount)
FROM t
WHERE NOT t.is_fund_transfer AND t.transaction_type IN ('Deposit', 'Withdrawal')
GROUP BY 2, 5, 6
