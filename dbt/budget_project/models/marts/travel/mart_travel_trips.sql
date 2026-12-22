-- Travel Stats trip picker: one row per trip (Place-MMYYYY) with its first
-- and last day and total.
SELECT
    trip,
    MIN(expense_date)                           AS first_day,
    MAX(expense_date)                           AS last_day,
    SUM(amount)                                 AS total
FROM {{ ref('mart_travel_trip_expenses') }}
WHERE trip IS NOT NULL AND trip <> ''
GROUP BY trip
