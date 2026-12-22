-- One row per expense category. chart_key ties a category to a Historical
-- card; "Others" is always drawn last.
SELECT
    c.id            AS category_id,
    c.name          AS category,
    c.chart_key,
    c.sort_order,
    c.is_active,
    c.is_system,
    c.name = 'Others' AS is_others
FROM {{ source('app', 'expense_categories') }} AS c
