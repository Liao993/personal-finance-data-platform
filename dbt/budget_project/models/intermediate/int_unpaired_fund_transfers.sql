-- Fund transfer rows with no partner (a move needs a Withdrawal and a
-- Deposit). A data issue to fix by hand; feeds a test, never a page.
WITH paired AS (
    SELECT withdrawal_transaction_id AS transaction_id FROM {{ ref('int_fund_transfer_pairs') }}
    UNION ALL
    SELECT deposit_transaction_id FROM {{ ref('int_fund_transfer_pairs') }}
)
SELECT t.transaction_id, t.transaction_date, t.transaction_type, t.amount,
       t.fund, t.account_name, t.transfer_group_id
FROM {{ ref('stg_transactions') }} AS t
WHERE t.is_fund_transfer
  AND t.transaction_id NOT IN (SELECT transaction_id FROM paired)
