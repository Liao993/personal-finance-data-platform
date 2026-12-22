-- Travel Stats: one row per Traveling expense with its me / others split.
-- Others = linked withdrawals from any fund other than the Trip fund (Admin
-- picker, travel_fund_name()), never more than the expense; no withdrawal or
-- the Trip fund = me (MONEY_RULES.md s.5 "Traveling Spending Stats").
WITH e AS (
    SELECT * FROM {{ ref('stg_expense') }} WHERE is_travel
),
others AS (
    SELECT t.expense_id, SUM(t.amount) AS amount
    FROM {{ ref('stg_transactions') }} AS t
    WHERE t.transaction_type = 'Withdrawal'
      AND t.expense_id IS NOT NULL
      AND t.fund IS DISTINCT FROM travel_fund_name()
    GROUP BY t.expense_id
)
SELECT
    e.expense_id,
    e.trip,
    e.expense_date,
    e.store                                     AS items,
    e.amount,
    e.travel_category,
    e.amount - LEAST(e.amount, COALESCE(o.amount, 0))   AS paid_by_me,
    LEAST(e.amount, COALESCE(o.amount, 0))      AS paid_by_others,
    e.paid_from_fund,
    e.split_fund,
    e.split_amount,
    e.payment_method,
    e.source_notes
FROM e
LEFT JOIN others AS o ON o.expense_id = e.expense_id
