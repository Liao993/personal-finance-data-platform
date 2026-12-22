-- Fund balance check 3: every fund transfer needs a partner row (a Withdrawal
-- and a Deposit). Also lists odd pairs (move_other: between House and Loans
-- out, or both sides in one fund). Fix in Admin > Transactions.
SELECT transaction_id, transaction_date, transaction_type, fund, amount,
       'no partner row' AS problem
FROM {{ ref('int_unpaired_fund_transfers') }}
UNION ALL
SELECT withdrawal_transaction_id, withdrawal_date, 'Withdrawal', from_fund, amount,
       'moved from ' || COALESCE(from_fund, '?') || ' to ' || COALESCE(to_fund, '?')
FROM {{ ref('int_fund_transfer_pairs') }}
WHERE move_type = 'move_other'
