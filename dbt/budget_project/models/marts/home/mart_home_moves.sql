-- Home "Fund transfers" and "Account transfers": one row per move.
-- move_type 'fund': a fund transfer pair from int_fund_transfer_pairs (the one
-- place that pairs the two sides), dated by the withdrawal side.
-- move_type 'account': a Transfer Out row, which names both accounts.
SELECT 'fund' AS move_type, p.withdrawal_transaction_id AS transaction_id,
       p.withdrawal_date AS move_date, p.month,
       p.from_fund AS from_name, p.to_fund AS to_name, p.amount
FROM {{ ref('int_fund_transfer_pairs') }} AS p

UNION ALL
SELECT 'account', t.transaction_id, t.transaction_date, t.month,
       t.account_name, t.transfer_to_account, t.amount
FROM {{ ref('stg_transactions') }} AS t
WHERE t.transaction_type = 'Transfer Out' AND t.transfer_to_account IS NOT NULL
