-- One row per expense row. Flags come from the same database function the
-- saving triggers use (expense_counts_in_monthly_saving), so dbt and the
-- write side never disagree on what is regular spending.
SELECT
    e.id                                        AS expense_id,
    e.date                                      AS expense_date,
    date_trunc('month', e.date)::date           AS month,
    EXTRACT(YEAR FROM e.date)::int              AS year,
    e.amount::numeric                           AS amount,
    e.items                                     AS store,
    e.category,
    e.payment_method,
    e.traveling_category                        AS travel_category,
    e.trip,
    e.house_category,
    e.source_notes,
    COALESCE(e.exclude_from_monthly, FALSE)     AS is_fund_paid,
    e.target_fund_category                      AS paid_from_fund,
    e.split_fund_category_1                     AS split_fund,
    COALESCE(e.split_amount_1, 0)::numeric      AS split_amount,
    COALESCE(e.category, '') = 'Traveling'      AS is_travel,
    COALESCE(trim(e.source_notes), '') = 'House_Sheet' AS is_house_sheet_row,
    expense_counts_in_monthly_saving(
        e.exclude_from_monthly, e.category, e.house_category
    )                                           AS counts_in_monthly_saving
FROM {{ source('app', 'expense') }} AS e
