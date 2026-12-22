-- House expenses grouped into Mortgage / Extra Mortgage / Regular / Repairs /
-- Tax / Other, with the year's regular-bills total and the year's total
-- without extra mortgage payments.
WITH house AS (
    SELECT e.*,
           CASE
               WHEN house_category = 'Mortgage'       THEN 'Mortgage'
               WHEN house_category = 'Extra Mortgage' THEN 'Extra Mortgage'
               WHEN house_category IN ('Internet', 'Electricity', 'Insurance',
                                       'Water & Sewage', 'Oil', 'Snow Removal')
                                                      THEN 'Regular Expenses'
               WHEN house_category LIKE '%Repair%'    THEN 'Repairs'
               WHEN house_category LIKE '%Tax%'       THEN 'Tax'
               ELSE 'Other'
           END AS house_group
    FROM expense e
    WHERE category = 'House' OR house_category IS NOT NULL
)
SELECT id, date, items, amount, category, payment_method, house_category, house_group,
       exclude_from_monthly,
       SUM(amount) FILTER (WHERE house_group = 'Regular Expenses')
           OVER (PARTITION BY EXTRACT(YEAR FROM date)) AS year_regular_expenses,
       SUM(amount) FILTER (WHERE house_group <> 'Extra Mortgage')
           OVER (PARTITION BY EXTRACT(YEAR FROM date)) AS year_total_without_extra_mortgage
FROM house
ORDER BY date DESC, id DESC;
