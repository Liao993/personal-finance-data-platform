-- Deposits and transfers with each fund's total for that type.
SELECT transaction_id, date, transaction_type, fund_category, amount,
       account_name, transfer_to_account, source_notes,
       SUM(amount) OVER (PARTITION BY transaction_type, fund_category) AS fund_type_total
FROM transactions
WHERE transaction_type = 'Deposit'
   OR transaction_type LIKE 'Transfer%'
ORDER BY transaction_type, date DESC, transaction_id DESC;
