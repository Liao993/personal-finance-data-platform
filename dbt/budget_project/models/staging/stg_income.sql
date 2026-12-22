-- One row per income row. Renames and flags only; no joins, no rules.
SELECT
    i.id                                        AS income_id,
    i.date                                      AS income_date,
    date_trunc('month', i.date)::date           AS month,
    EXTRACT(YEAR FROM i.date)::int              AS year,
    i.amount::numeric                           AS amount,
    i.source,
    i.payer,
    COALESCE(i.exclude_from_monthly, FALSE)     AS is_one_time,
    COALESCE(i.regular, TRUE)                   AS is_regular,
    i.deposit_account,
    i.fund_category                             AS fund
FROM {{ source('app', 'income') }} AS i
