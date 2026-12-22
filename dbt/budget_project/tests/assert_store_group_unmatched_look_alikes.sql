-- Expenses that fell into "Everything else" although the store name looks
-- like a grocery store or gas station: add a keyword in Admin > Categories &
-- accounts > Card store groups. Always a warning (a list to look at).
{{ config(severity='warn') }}
SELECT expense_id, expense_date, store, category, travel_category
FROM {{ ref('int_expense_labelled') }}
WHERE movement_kind <> 'house_sheet_cost'
  AND store_group IS NULL
  AND store ~* '(market|grocer|supermarch|food ?store|fresh|petro|fuel|gas ?station)'
