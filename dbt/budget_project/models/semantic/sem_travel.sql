-- The table behind the travel metrics (semantic_layer.yml): every expense on
-- the Travel page plus the trip's month. That month comes from the trip name
-- (Place-MMYYYY), not the expense dates, so a hotel paid months early stays in
-- the trip's year, like the page's trip list; a name without one uses the
-- trip's first expense.
SELECT
    e.expense_id,
    e.trip,
    t.trip_month,
    COALESCE(e.travel_category, 'Others')::text AS travel_category,
    e.amount,
    e.paid_by_me,
    e.paid_by_others
FROM {{ ref('mart_travel_trip_expenses') }} AS e
JOIN {{ ref('mart_travel_trips') }} AS t ON t.trip = e.trip
