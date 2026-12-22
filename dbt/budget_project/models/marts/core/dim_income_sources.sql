-- One row per income source. The Investment tick makes one-time income
-- "Investment" on Home (MONEY_RULES.md s.5).
SELECT
    s.id            AS income_source_id,
    s.name          AS source,
    s.is_investment,
    s.sort_order,
    s.is_active
FROM {{ source('app', 'income_sources') }} AS s
