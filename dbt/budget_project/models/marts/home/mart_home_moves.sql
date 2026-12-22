-- Home "Fund transfers" and "Account transfers": one row per move.
-- move_type 'fund': a fund transfer pair (old pairs without a group id match
-- on date, amount and account), dated by the withdrawal side.
-- move_type 'account': a Transfer Out row, which names both accounts.
WITH t AS (
    SELECT * FROM {{ ref('stg_transactions') }}
)
SELECT 'fund' AS move_type, w.transaction_id, w.transaction_date AS move_date, w.month,
       w.fund AS from_name, d.fund AS to_name, w.amount
FROM t AS w
JOIN t AS d
  ON d.is_fund_transfer AND d.transaction_type = 'Deposit'
 AND (d.transfer_group_id = w.transfer_group_id
      OR (w.transfer_group_id IS NULL AND d.transfer_group_id IS NULL
          AND d.transaction_date = w.transaction_date AND d.amount = w.amount
          AND d.account_name = w.account_name
          AND d.fund IS DISTINCT FROM w.fund))
WHERE w.is_fund_transfer AND w.transaction_type = 'Withdrawal'

UNION ALL
SELECT 'account', t.transaction_id, t.transaction_date, t.month,
       t.account_name, t.transfer_to_account, t.amount
FROM t
WHERE t.transaction_type = 'Transfer Out' AND t.transfer_to_account IS NOT NULL
