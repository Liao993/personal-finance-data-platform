-- Fund balance check 1: a row whose stored sign does not match its type
-- (Withdrawal / Transfer Out must be negative, Deposit / Transfer In
-- positive). Current Saving adds the stored amount, so each row here makes
-- a fund balance wrong. Fix: flip the sign in Admin > Transactions.
SELECT transaction_id, transaction_date, account_name, transaction_type, amount_stored, fund
FROM {{ ref('stg_transactions') }}
WHERE (transaction_type IN ('Withdrawal', 'Transfer Out') AND amount_stored > 0)
   OR (transaction_type IN ('Deposit', 'Transfer In') AND amount_stored < 0)
