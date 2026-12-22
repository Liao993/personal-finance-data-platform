-- Every withdrawal with its fund's total, and the trip and expense it paid
-- for (travel withdrawals). Add  AND f.fund_type = 'short_term'  (or
-- 'medium_term', 'emergency', ...) to see one type; types are set on Admin > Funds.
SELECT t.transaction_id, t.date, t.fund_category, f.fund_type, t.amount,
       t.account_name, t.source_notes,
       COALESCE(t.trip, e.trip) AS trip,
       e.items                  AS expense_items,
       SUM(t.amount) OVER (PARTITION BY t.fund_category) AS fund_total
FROM transactions t
LEFT JOIN fund_categories f ON f.name = t.fund_category
LEFT JOIN expense e         ON e.id = t.expense_id
WHERE t.transaction_type = 'Withdrawal'
ORDER BY f.sort_order NULLS LAST, t.fund_category, t.date DESC;
