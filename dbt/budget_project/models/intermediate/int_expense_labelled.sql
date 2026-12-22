-- Each expense row with its movement_kind (MONEY_RULES.md s.1, s.4) and its
-- card store group (database function store_group_match, s.5).
-- A ticked (fund-paid) expense is labelled expense_paid_by_fund: its money is
-- counted once, on its linked Withdrawal (fund_paid_spending, ...).
SELECT
    e.expense_id,
    e.expense_date,
    e.month,
    e.year,
    e.amount,
    e.store,
    e.category,
    e.travel_category,
    e.trip,
    e.payment_method,
    e.house_category,
    e.is_fund_paid,
    e.paid_from_fund,
    CASE
        WHEN e.is_travel                    THEN 'travel_spending'
        WHEN e.counts_in_monthly_saving     THEN 'non_housing_spending'
        WHEN e.is_house_sheet_row
          OR e.house_category IS NOT NULL
          OR e.category = 'House'           THEN 'house_sheet_cost'
        ELSE 'expense_paid_by_fund'
    END                                         AS movement_kind,
    CASE WHEN e.is_house_sheet_row THEN NULL ELSE g.group_name END AS store_group
FROM {{ ref('stg_expense') }} AS e
LEFT JOIN LATERAL store_group_match(e.store, e.category, e.travel_category) AS g ON TRUE
