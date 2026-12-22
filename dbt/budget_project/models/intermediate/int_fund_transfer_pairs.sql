-- One row per fund transfer: the Withdrawal side paired with its Deposit.
-- Newer rows share a transfer_group_id; old rows (before group ids) are
-- matched on date + amount + account, one to one (the nth withdrawal of a
-- day/amount/account with the nth deposit), so no row is counted twice.
-- move_type follows MONEY_RULES.md s.4, with House and Loans out found by
-- their role (fund_name_for_role), like the app.
WITH t AS (
    SELECT * FROM {{ ref('stg_transactions') }}
    WHERE is_fund_transfer AND transaction_type IN ('Withdrawal', 'Deposit')
),
by_group AS (
    SELECT w.transaction_id AS withdrawal_id, d.transaction_id AS deposit_id,
           'transfer_group_id'::text AS match_method
    FROM t AS w
    JOIN t AS d
      ON d.transfer_group_id = w.transfer_group_id
     AND d.transaction_type = 'Deposit'
    WHERE w.transaction_type = 'Withdrawal'
      AND w.transfer_group_id IS NOT NULL
),
old_rows AS (
    SELECT t.*,
           row_number() OVER (
               PARTITION BY transaction_type, transaction_date, amount, account_name
               ORDER BY transaction_id
           ) AS nth
    FROM t
    WHERE transfer_group_id IS NULL
),
by_match AS (
    SELECT w.transaction_id, d.transaction_id, 'date_amount_account'::text
    FROM old_rows AS w
    JOIN old_rows AS d
      ON d.transaction_type = 'Deposit'
     AND d.transaction_date = w.transaction_date
     AND d.amount = w.amount
     AND d.account_name = w.account_name
     AND d.nth = w.nth
     AND d.fund IS DISTINCT FROM w.fund
    WHERE w.transaction_type = 'Withdrawal'
),
pairs AS (
    SELECT * FROM by_group
    UNION ALL
    SELECT * FROM by_match
),
funds AS (
    SELECT fund, (is_house_deposit_fund OR is_loans_role_fund) AS is_spent_into,
           is_house_deposit_fund, is_loans_role_fund
    FROM {{ ref('dim_funds') }}
)
SELECT
    p.withdrawal_id                             AS withdrawal_transaction_id,
    p.deposit_id                                AS deposit_transaction_id,
    w.fund                                      AS from_fund,
    d.fund                                      AS to_fund,
    w.transaction_date                          AS withdrawal_date,
    d.transaction_date                          AS deposit_date,
    w.month,
    w.year,
    w.amount,
    w.account_name,
    w.transfer_group_id,
    p.match_method,
    CASE
        WHEN w.fund IS NOT DISTINCT FROM d.fund                            THEN 'move_other'
        WHEN NOT COALESCE(ff.is_spent_into, FALSE)
             AND NOT COALESCE(tf.is_spent_into, FALSE)                     THEN 'move_between_savings'
        WHEN NOT COALESCE(ff.is_spent_into, FALSE) AND tf.is_house_deposit_fund THEN 'move_into_house'
        WHEN NOT COALESCE(ff.is_spent_into, FALSE) AND tf.is_loans_role_fund    THEN 'move_into_loans'
        WHEN ff.is_house_deposit_fund AND NOT COALESCE(tf.is_spent_into, FALSE) THEN 'move_out_of_house'
        WHEN ff.is_loans_role_fund AND NOT COALESCE(tf.is_spent_into, FALSE)    THEN 'move_out_of_loans'
        ELSE 'move_other'
    END                                         AS move_type
FROM pairs AS p
JOIN t AS w ON w.transaction_id = p.withdrawal_id
JOIN t AS d ON d.transaction_id = p.deposit_id
LEFT JOIN funds AS ff ON ff.fund = w.fund
LEFT JOIN funds AS tf ON tf.fund = d.fund
