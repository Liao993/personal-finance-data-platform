-- Every income row, newest first, with its year's total.
-- (Was "View All Income" on the Statement Viewer.)
SELECT i.*,
       SUM(amount) OVER (PARTITION BY EXTRACT(YEAR FROM date)) AS year_total
FROM income i
ORDER BY date DESC;
