-- Historical chart 1 switch "Regular spending by category per month"
-- (Stage 6b): the whole monthly budget per month, from earning only (no
-- fund withdrawals, no travel): Housing = the monthly "saved from" deposit
-- into the House fund, plus each non-housing category (MONEY_RULES.md s.1).
SELECT
    month,
    'Housing'::text                             AS category,
    TRUE                                        AS is_housing,
    SUM(amount)                                 AS amount
FROM {{ ref('fct_money_movements') }}
WHERE movement_kind = 'housing_monthly_deposit'
GROUP BY month

UNION ALL

SELECT
    month,
    COALESCE(category, 'Others'),
    FALSE,
    SUM(amount)
FROM {{ ref('fct_money_movements') }}
WHERE movement_kind = 'non_housing_spending'
GROUP BY month, COALESCE(category, 'Others')
