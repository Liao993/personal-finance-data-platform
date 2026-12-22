-- Calendar spine, one row per month from the first money row to this month (or the latest row),
-- so charts can show months with no rows as 0.
WITH bounds AS (
    SELECT
        LEAST(
            (SELECT MIN(date) FROM {{ source('app', 'income') }}),
            (SELECT MIN(date) FROM {{ source('app', 'expense') }}),
            (SELECT MIN(date) FROM {{ source('app', 'transactions') }})
        ) AS first_day,
        GREATEST(
            CURRENT_DATE,
            (SELECT MAX(date) FROM {{ source('app', 'income') }}),
            (SELECT MAX(date) FROM {{ source('app', 'expense') }}),
            (SELECT MAX(date) FROM {{ source('app', 'transactions') }})
        ) AS last_day
)
SELECT
    m::date                                     AS month,
    EXTRACT(YEAR FROM m)::int                   AS year,
    EXTRACT(MONTH FROM m)::int                  AS month_number,
    to_char(m, 'Mon')                           AS month_label,
    (m + interval '1 month')::date              AS next_month
FROM bounds,
     generate_series(
         date_trunc('month', COALESCE(bounds.first_day, CURRENT_DATE)),
         date_trunc('month', bounds.last_day),
         interval '1 month'
     ) AS m
