-- Travel Stats, Compare trips tab: every expense that belongs to a trip, with
-- the trip's month and days and when it was paid (booked ahead, on the trip,
-- after it). Same rows and amounts as mart_travel_trip_expenses.
SELECT
    e.expense_id,
    e.trip,
    t.trip_month,
    t.trip_start,
    t.trip_end,
    t.trip_days,
    e.expense_date,
    e.items,
    COALESCE(e.travel_category, 'Others')::text AS travel_category,
    CASE
        WHEN e.expense_date < t.trip_start THEN 'Booked ahead'
        WHEN e.expense_date > t.trip_end THEN 'After the trip'
        ELSE 'On the trip'
    END                                         AS paid_when,
    e.amount,
    e.paid_by_me,
    e.paid_by_others
FROM {{ ref('mart_travel_trip_expenses') }} AS e
JOIN {{ ref('mart_travel_trips') }} AS t ON t.trip = e.trip
