-- Spending per year and category, with yearly totals with and without House.
-- Extra mortgage payments are left out (they are prepayments, not spending).
WITH spending AS (
    SELECT *
    FROM expense
    WHERE house_category IS DISTINCT FROM 'Extra Mortgage'
)
SELECT EXTRACT(YEAR FROM date)                                   AS year,
       category,
       exclude_from_monthly,
       SUM(amount)                                               AS total_amount,
       SUM(SUM(amount) FILTER (WHERE category <> 'House'))
           OVER (PARTITION BY EXTRACT(YEAR FROM date))           AS year_total_excluding_house,
       SUM(SUM(amount) FILTER (WHERE category = 'House'))
           OVER (PARTITION BY EXTRACT(YEAR FROM date))           AS year_total_house,
       SUM(SUM(amount)) OVER (PARTITION BY EXTRACT(YEAR FROM date)) AS year_total
FROM spending
GROUP BY EXTRACT(YEAR FROM date), category, exclude_from_monthly
ORDER BY year DESC, exclude_from_monthly, total_amount DESC;
