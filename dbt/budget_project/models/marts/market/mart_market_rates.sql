-- AI Chat: the newest value of each public Bank of Canada rate, and the one a
-- year before it (the last one published on or before that day). For consumer
-- prices (cpi) the change over the year is the inflation rate.
WITH rates AS (
    SELECT series, date, value
    FROM {{ source('app', 'bank_of_canada_rates') }}
),

newest AS (
    SELECT DISTINCT ON (series) series, date, value
    FROM rates
    ORDER BY series, date DESC
)

SELECT
    n.series,
    n.date,
    n.value,
    b.date                                              AS date_year_before,
    b.value                                             AS value_year_before,
    ROUND((n.value / NULLIF(b.value, 0) - 1) * 100, 2)  AS change_pct
FROM newest AS n
LEFT JOIN LATERAL (
    SELECT r.date, r.value
    FROM rates AS r
    WHERE r.series = n.series
      AND r.date <= n.date - INTERVAL '1 year'
    ORDER BY r.date DESC
    LIMIT 1
) AS b ON TRUE
