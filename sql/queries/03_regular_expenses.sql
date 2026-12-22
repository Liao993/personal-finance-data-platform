-- Day-to-day expenses (no travel, no house, counted in the monthly budget),
-- with yearly totals for Grocery, Donation and everything.
-- Categories are found by chart key (Admin > Categories), so a rename in the
-- app does not break this query.
WITH keyed AS (
    SELECT
        MAX(name) FILTER (WHERE chart_key = 'grocery')  AS grocery,
        MAX(name) FILTER (WHERE chart_key = 'donation') AS donation
    FROM expense_categories
)
SELECT e.id, e.date, e.items, e.amount, e.category, e.payment_method, e.source_notes,
       SUM(e.amount) FILTER (WHERE e.category = k.grocery)
           OVER (PARTITION BY EXTRACT(YEAR FROM e.date))  AS grocery_year_total,
       SUM(e.amount) FILTER (WHERE e.category = k.donation)
           OVER (PARTITION BY EXTRACT(YEAR FROM e.date))  AS donation_year_total,
       SUM(e.amount) OVER (PARTITION BY EXTRACT(YEAR FROM e.date)) AS year_total
FROM expense e
CROSS JOIN keyed k
WHERE e.category NOT IN ('Traveling', 'House')
  AND e.house_category IS NULL
  AND NOT e.exclude_from_monthly
ORDER BY e.date DESC, e.id DESC;
