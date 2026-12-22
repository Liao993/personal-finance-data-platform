-- One row per day. dbt's semantic layer (MetricFlow) needs a daily calendar
-- before it accepts any metric; no page reads it.
SELECT d::date AS day
FROM generate_series(
    (SELECT MIN(month) FROM {{ ref('dim_date') }}),
    (SELECT MAX(next_month) FROM {{ ref('dim_date') }}) - 1,
    interval '1 day'
) AS d
