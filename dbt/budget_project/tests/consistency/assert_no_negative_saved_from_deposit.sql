-- Consistency check 2: a "saved from" Deposit below 0 (the old Monthly
-- Saving bug). Fix: Rerun Calculation for that month.
SELECT transaction_id, transaction_date, fund, amount_stored, source_notes
FROM {{ ref('stg_transactions') }}
WHERE transaction_type = 'Deposit'
  AND COALESCE(source_notes, '') LIKE 'saved from%'
  AND amount_stored < 0
