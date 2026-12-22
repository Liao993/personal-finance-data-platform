-- Grocery spending per year and store. Stores are the names on
-- Admin > Stores (common_stores): an expense whose items text contains a
-- store's name counts for that store; the rest is "Other".
WITH grocery AS (
    SELECT name FROM expense_categories WHERE chart_key = 'grocery'
),
lines AS (
    SELECT e.date, e.amount,
           COALESCE((SELECT s.name
                     FROM common_stores s
                     WHERE s.is_active
                       AND UPPER(e.items) LIKE '%' || UPPER(s.name) || '%'
                     ORDER BY s.sort_order, s.name
                     LIMIT 1), 'Other') AS store
    FROM expense e
    WHERE e.category IN (SELECT name FROM grocery)
      AND NOT e.exclude_from_monthly
)
SELECT EXTRACT(YEAR FROM date)                                    AS year,
       store,
       SUM(amount)                                                AS total_amount,
       SUM(SUM(amount)) OVER (PARTITION BY EXTRACT(YEAR FROM date)) AS year_grocery_total
FROM lines
GROUP BY EXTRACT(YEAR FROM date), store
ORDER BY year DESC, total_amount DESC;
