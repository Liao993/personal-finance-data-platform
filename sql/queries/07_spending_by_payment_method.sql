-- Spending per card / payment method and month (travel left out).
-- Change the start date to look further back.
SELECT payment_method,
       date_trunc('month', date)::date AS month,
       exclude_from_monthly,
       SUM(amount)                     AS total_amount
FROM expense
WHERE category <> 'Traveling'
  AND payment_method IS NOT NULL
  AND date >= date_trunc('year', current_date) - INTERVAL '1 year'
GROUP BY payment_method, date_trunc('month', date), exclude_from_monthly
ORDER BY payment_method, month DESC;
