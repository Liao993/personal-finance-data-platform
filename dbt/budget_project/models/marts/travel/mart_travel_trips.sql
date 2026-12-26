-- Travel Stats: one row per trip (Place-MMYYYY) with its month, first and last
-- expense, total, and the days it lasted.
--
-- Nobody types in when a trip started, so its days are estimated from the
-- expense dates (gaps and islands): dates at most 7 days apart form one block,
-- and the trip is the block that touches the trip's month with the most
-- spending days (a tie takes the later one). Flights and hotels paid weeks
-- before fall in an earlier block: booked ahead, not trip days.
WITH e AS (
    SELECT * FROM {{ ref('mart_travel_trip_expenses') }}
    WHERE trip IS NOT NULL AND trip <> ''
),
trips AS (
    SELECT
        trip,
        -- The month in the name, else the month of the first expense.
        COALESCE(
            CASE WHEN TRIM(trip) ~ '^\S.*-(0[1-9]|1[0-2])(19|20)[0-9]{2}$'
                 THEN to_date(RIGHT(TRIM(trip), 6), 'MMYYYY') END,
            date_trunc('month', MIN(expense_date))::date
        )                                       AS trip_month,
        MIN(expense_date)                       AS first_day,
        MAX(expense_date)                       AS last_day,
        SUM(amount)                             AS total
    FROM e
    GROUP BY trip
),
days AS (
    SELECT DISTINCT trip, expense_date FROM e
),
gaps AS (
    SELECT
        trip,
        expense_date,
        expense_date - LAG(expense_date) OVER (PARTITION BY trip ORDER BY expense_date) AS gap
    FROM days
),
numbered AS (
    SELECT
        trip,
        expense_date,
        COUNT(*) FILTER (WHERE gap > 7) OVER (PARTITION BY trip ORDER BY expense_date) AS block_no
    FROM gaps
),
blocks AS (
    SELECT
        trip,
        MIN(expense_date)                       AS block_start,
        MAX(expense_date)                       AS block_end,
        COUNT(*)                                AS spending_days
    FROM numbered
    GROUP BY trip, block_no
),
stay AS (
    SELECT DISTINCT ON (b.trip) b.trip, b.block_start, b.block_end
    FROM blocks AS b
    JOIN trips AS t ON t.trip = b.trip
    ORDER BY
        b.trip,
        (b.block_start < t.trip_month + INTERVAL '1 month' AND b.block_end >= t.trip_month) DESC,
        b.spending_days DESC,
        b.block_start DESC
)
SELECT
    t.trip,
    t.trip_month,
    t.first_day,
    t.last_day,
    t.total,
    s.block_start                               AS trip_start,
    s.block_end                                 AS trip_end,
    s.block_end - s.block_start + 1             AS trip_days
FROM trips AS t
JOIN stay AS s ON s.trip = t.trip
