-- One row per transactions row. amount is always positive; direction says
-- which way the money moved (old rows may store a Withdrawal as a positive
-- number, so never trust the stored sign: amount_stored keeps it for the
-- balance checks).
SELECT
    t.transaction_id,
    t.date                                      AS transaction_date,
    date_trunc('month', t.date)::date           AS month,
    EXTRACT(YEAR FROM t.date)::int              AS year,
    t.account_name,
    t.transaction_type,
    CASE WHEN t.transaction_type IN ('Deposit', 'Transfer In') THEN 'in' ELSE 'out' END
                                                AS direction,
    ABS(t.amount)::numeric                      AS amount,
    t.amount::numeric                           AS amount_stored,
    t.fund_category                             AS fund,
    t.transfer_to_account,
    COALESCE(t.fund_transfer, FALSE)            AS is_fund_transfer,
    t.transfer_group_id,
    t.expense_id,
    t.income_id,
    t.trip,
    COALESCE(t.others_money, FALSE)             AS is_others_money,
    t.source_notes,
    -- "saved from YYYY MM": the monthly split (House deposit included).
    (t.transaction_type = 'Deposit' AND NOT COALESCE(t.fund_transfer, FALSE)
        AND COALESCE(t.source_notes, '') ILIKE 'saved from%')
                                                AS is_saved_from,
    -- "saved from YYYY MM - adjustment": a short month's Emergency withdrawal.
    (t.transaction_type = 'Withdrawal' AND NOT COALESCE(t.fund_transfer, FALSE)
        AND COALESCE(t.source_notes, '') LIKE 'saved from % - adjustment')
                                                AS is_saving_adjustment
FROM {{ source('app', 'transactions') }} AS t
