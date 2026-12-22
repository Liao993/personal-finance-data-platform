-- Current Saving: the balance of every fund in every account, today.
-- Balance = the stored signed amounts added up (deposits +, withdrawals and
-- Transfer Out -), linked expense withdrawals included (MONEY_RULES.md s.5
-- "Current Saving Status"). The page pivots it (funds = rows, accounts =
-- columns), hides House, puts Loans out below the Total and sums hidden
-- accounts into "Other accounts (not in summary)".
SELECT
    t.fund,
    t.account_name,
    SUM(t.amount_stored)                        AS balance
FROM {{ ref('stg_transactions') }} AS t
GROUP BY t.fund, t.account_name
