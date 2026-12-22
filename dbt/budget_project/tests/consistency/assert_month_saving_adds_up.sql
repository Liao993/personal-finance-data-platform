-- Consistency check 1 (consistency_check.sql): a month that was split on
-- Monthly Saving must add up: monthly earning - regular spending (non-housing)
-- = its "saved from" rows (House deposit included, the Emergency adjustment
-- counted negative), within $0.05. Same sums as resync_month_saving().
-- Each row is a month to fix (usually: Rerun Calculation for that month).
WITH split_months AS (
    SELECT DISTINCT month FROM {{ ref('stg_transactions') }}
    WHERE COALESCE(source_notes, '') LIKE 'saved from%'
),
earning AS (
    SELECT month, SUM(amount) AS amt FROM {{ ref('stg_income') }}
    WHERE NOT is_one_time GROUP BY 1
),
spending AS (
    SELECT month, SUM(amount) AS amt FROM {{ ref('stg_expense') }}
    WHERE counts_in_monthly_saving GROUP BY 1
),
saved AS (
    SELECT month,
           SUM(CASE WHEN transaction_type = 'Deposit' THEN amount ELSE -amount END) AS amt
    FROM {{ ref('stg_transactions') }}
    WHERE COALESCE(source_notes, '') LIKE 'saved from%'
      AND expense_id IS NULL AND NOT is_fund_transfer
    GROUP BY 1
)
SELECT m.month,
       COALESCE(e.amt, 0) - COALESCE(s.amt, 0)                    AS earning_minus_spending,
       COALESCE(v.amt, 0)                                         AS saved_rows,
       COALESCE(e.amt, 0) - COALESCE(s.amt, 0) - COALESCE(v.amt, 0) AS gap
FROM split_months AS m
LEFT JOIN earning AS e USING (month)
LEFT JOIN spending AS s USING (month)
LEFT JOIN saved AS v USING (month)
WHERE ABS(COALESCE(e.amt, 0) - COALESCE(s.amt, 0) - COALESCE(v.amt, 0)) > 0.05
