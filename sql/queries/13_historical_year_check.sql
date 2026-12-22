-- Historical Stats, per year, from the raw tables (read-only).
-- Same rules as the page (app/utils/money_rules.py), so you can compare one
-- year with your own numbers. Totals per year; the page's default divides by
-- the months that have data.
--   monthly_income  income counted monthly, no investment sources
--   investment      sources ticked Investment (Admin > Income sources)
--   drawdown        Emergency Funds withdrawals with no linked expense
--   housing         "saved from" deposits into the House-type fund
--   non_housing     expenses that count in the monthly saving (no Traveling)
--   fund_saving     "saved from" deposits into every other fund
WITH m AS (
    SELECT EXTRACT(YEAR FROM date)::int AS year, 'monthly_income' AS what, amount
    FROM income
    WHERE NOT COALESCE(exclude_from_monthly, FALSE)
      AND source NOT IN (SELECT name FROM income_sources WHERE is_investment)
    UNION ALL
    SELECT EXTRACT(YEAR FROM date)::int, 'investment', amount
    FROM income
    WHERE source IN (SELECT name FROM income_sources WHERE is_investment)
    UNION ALL
    SELECT EXTRACT(YEAR FROM date)::int, 'drawdown', ABS(amount)
    FROM transactions
    WHERE transaction_type = 'Withdrawal' AND fund_transfer = FALSE
      AND expense_id IS NULL
      AND fund_category = fund_name_for_role('emergency', 'Emergency Funds')
    UNION ALL
    SELECT EXTRACT(YEAR FROM date)::int,
           CASE WHEN fund_category = fund_name_for_role('house', 'House')
                THEN 'housing' ELSE 'fund_saving' END,
           ABS(amount)
    FROM transactions
    WHERE transaction_type = 'Deposit' AND fund_transfer = FALSE
      AND COALESCE(source_notes, '') ILIKE 'saved from%'
    UNION ALL
    SELECT EXTRACT(YEAR FROM date)::int, 'non_housing', amount
    FROM expense
    WHERE expense_counts_in_monthly_saving(exclude_from_monthly, category, house_category)
)
SELECT year,
       SUM(amount) FILTER (WHERE what = 'monthly_income') AS monthly_income,
       SUM(amount) FILTER (WHERE what = 'drawdown')       AS drawdown,
       SUM(amount) FILTER (WHERE what = 'investment')     AS investment,
       SUM(amount) FILTER (WHERE what = 'housing')        AS housing,
       SUM(amount) FILTER (WHERE what = 'non_housing')    AS non_housing,
       SUM(amount) FILTER (WHERE what = 'fund_saving')    AS fund_saving
FROM m
GROUP BY year
ORDER BY year;
