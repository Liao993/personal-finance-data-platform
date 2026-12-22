-- One row per fund with its type, saving settings and the jobs it does.
-- Roles are found like the database function fund_name_for_role(): the
-- Admin pickers (trip fund, cover fund) and, for a type, the first fund of
-- that type in Display order. Code never uses a fund's name.
WITH f AS (
    SELECT * FROM {{ source('app', 'fund_categories') }}
),
first_of_type AS (
    SELECT DISTINCT ON (fund_type) fund_type, name
    FROM f
    ORDER BY fund_type, display_order NULLS LAST, name
)
SELECT
    f.id                                        AS fund_id,
    f.name                                      AS fund,
    f.fund_type,
    CASE f.fund_type
        WHEN 'emergency'   THEN 'Emergency'
        WHEN 'short_term'  THEN 'Short-term'
        WHEN 'medium_term' THEN 'Medium-term'
        WHEN 'long_term'   THEN 'Long-term (retirement)'
        WHEN 'family'     THEN 'Family'
        WHEN 'house'       THEN 'House'
        WHEN 'loans'       THEN 'Loans out'
        ELSE 'Other'
    END                                         AS fund_type_label,
    f.saving_pct::numeric                       AS saving_pct,
    f.adjust_order,
    f.display_order,
    f.is_active,
    f.is_trip_fund,
    f.is_cover_fund,
    -- On Investment Portfolio (account cash rows, Investment Strategy).
    f.is_investment_fund,
    f.fund_type = 'house'                       AS is_house,
    f.fund_type = 'loans'                       AS is_loans,
    -- House = money put toward the house, Loans out = money lent: not savings.
    f.fund_type NOT IN ('house', 'loans')       AS is_saving_fund,
    f.fund_type IN ('medium_term', 'long_term') AS is_long_term,
    -- The one fund that does each job (same answer as fund_name_for_role).
    f.name = fund_name_for_role('house', 'House')         AS is_house_deposit_fund,
    f.name = fund_name_for_role('loans', 'Loans out')     AS is_loans_role_fund,
    f.name = fund_name_for_role('emergency', 'Emergency Funds') AS is_emergency_role_fund,
    f.name = fund_name_for_role('travel', 'Traveling Funds')    AS is_travel_role_fund,
    (fot.name IS NOT NULL)                      AS is_first_of_type
FROM f
LEFT JOIN first_of_type AS fot
       ON fot.fund_type = f.fund_type AND fot.name = f.name
