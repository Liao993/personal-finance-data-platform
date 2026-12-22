-- Consistency check 3: a Withdrawal with no expense that is not a fund
-- transfer, not the automatic "saved from YYYY MM - adjustment", not from the
-- House fund (house account bills are kept apart) and not a plain withdrawal
-- (not my money). Every spending withdrawal should come from a ticked
-- expense (MONEY_RULES.md s.2). Fix: link it to an expense, or make it a
-- fund transfer / plain withdrawal.
SELECT t.transaction_id, t.transaction_date, t.fund, t.amount_stored, t.source_notes
FROM {{ ref('stg_transactions') }} AS t
LEFT JOIN {{ ref('dim_funds') }} AS f ON f.fund = t.fund
WHERE t.transaction_type = 'Withdrawal'
  AND t.expense_id IS NULL
  AND NOT t.is_fund_transfer
  AND NOT t.is_saving_adjustment
  AND NOT COALESCE(f.is_house_deposit_fund, FALSE)
  AND NOT t.is_others_money
