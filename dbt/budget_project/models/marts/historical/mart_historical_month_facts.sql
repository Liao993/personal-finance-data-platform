-- Historical Stats: every month's facts in one long table (one row per
-- month x fact x keys). The backend splits it by `fact` into the MonthFacts
-- lists; period maths (a year, all years, Totals / average, %) stays in
-- Python (utils/money_rules.py). Travel and Loans out are left out as
-- MONEY_RULES.md s.5 "Historical Stats" says. Amounts are positive, except
-- moved_into_house (a move back out of House is negative).
--
-- fact             keys used
-- income           source, payer, is_excluded, is_regular
-- spending         category                (non-housing from earning)
-- saved            fund                    ("saved from" deposits, House incl.)
-- direct_income    fund, source            (deposits of one-time income)
-- drawdown         -                       (Emergency fund, no expense)
-- fund_spending    category, fund          (ticked expenses, not travel/House/Loans)
-- withdrawals      fund                    (every withdrawal, no fund transfers)
-- moved_into_house fund                    (fund it came from)
-- fund_move        fund, to_fund           (every fund transfer pair)
-- other_deposit    fund                    (deposits with no income row)
WITH t AS (
    SELECT * FROM {{ ref('stg_transactions') }}
),
e AS (
    SELECT * FROM {{ ref('stg_expense') }}
),
roles AS (
    SELECT fund_name_for_role('house', 'House')               AS house,
           fund_name_for_role('loans', 'Loans out')           AS loans,
           fund_name_for_role('emergency', 'Emergency Funds') AS emergency
),
facts AS (
    -- Income; repayments paid into Loans out are not income (money owed to me).
    SELECT 'income' AS fact, i.month, NULL AS fund, NULL AS to_fund, NULL AS category,
           i.source, i.payer, i.is_one_time AS is_excluded, i.is_regular, SUM(i.amount) AS amount
    FROM {{ ref('stg_income') }} AS i
    WHERE NOT EXISTS (SELECT 1 FROM t, roles
                      WHERE t.income_id = i.income_id AND t.fund = roles.loans)
    GROUP BY i.month, i.source, i.payer, i.is_one_time, i.is_regular

    UNION ALL
    SELECT 'spending', e.month, NULL, NULL, e.category, NULL, NULL, NULL, NULL, SUM(e.amount)
    FROM e WHERE e.counts_in_monthly_saving
    GROUP BY e.month, e.category

    UNION ALL
    SELECT 'saved', t.month, t.fund, NULL, NULL, NULL, NULL, NULL, NULL, SUM(t.amount)
    FROM t WHERE t.is_saved_from
    GROUP BY t.month, t.fund

    UNION ALL
    SELECT 'direct_income', t.month, t.fund, NULL, NULL, i.source, NULL, NULL, NULL, SUM(t.amount)
    FROM t
    JOIN {{ ref('stg_income') }} AS i ON i.income_id = t.income_id
    CROSS JOIN roles
    WHERE t.transaction_type = 'Deposit' AND NOT t.is_fund_transfer AND NOT t.is_saved_from
      AND COALESCE(t.fund, '') <> roles.loans
    GROUP BY t.month, t.fund, i.source

    UNION ALL
    SELECT 'drawdown', t.month, NULL, NULL, NULL, NULL, NULL, NULL, NULL, SUM(t.amount)
    FROM t CROSS JOIN roles
    WHERE t.transaction_type = 'Withdrawal' AND NOT t.is_fund_transfer
      AND t.expense_id IS NULL AND NOT t.is_others_money AND t.fund = roles.emergency
    GROUP BY t.month

    UNION ALL
    SELECT 'fund_spending', t.month, t.fund, NULL, e.category, NULL, NULL, NULL, NULL, SUM(t.amount)
    FROM t
    JOIN e ON e.expense_id = t.expense_id
    CROSS JOIN roles
    WHERE t.transaction_type = 'Withdrawal' AND NOT t.is_fund_transfer
      AND COALESCE(e.category, '') <> 'Traveling'
      AND COALESCE(t.fund, '') <> roles.house
      AND COALESCE(t.fund, '') <> roles.loans
    GROUP BY t.month, t.fund, e.category

    UNION ALL
    SELECT 'withdrawals', t.month, t.fund, NULL, NULL, NULL, NULL, NULL, NULL, SUM(t.amount)
    FROM t WHERE t.transaction_type = 'Withdrawal' AND NOT t.is_fund_transfer
    GROUP BY t.month, t.fund

    UNION ALL
    -- Moved into House from another fund (dated by the deposit side); a move
    -- back out of House undoes it (negative, dated by the withdrawal side).
    SELECT 'moved_into_house', m.month, m.fund, NULL, NULL, NULL, NULL, NULL, NULL, SUM(m.amount)
    FROM (
        SELECT t.month, src.fund, t.amount
        FROM t CROSS JOIN roles
        LEFT JOIN t AS src
          ON src.transfer_group_id = t.transfer_group_id
         AND src.transaction_type = 'Withdrawal' AND src.is_fund_transfer
        WHERE t.transaction_type = 'Deposit' AND t.is_fund_transfer
          AND t.fund = roles.house AND COALESCE(src.fund, '') <> roles.house
        UNION ALL
        SELECT t.month, dst.fund, -t.amount
        FROM t CROSS JOIN roles
        LEFT JOIN t AS dst
          ON dst.transfer_group_id = t.transfer_group_id
         AND dst.transaction_type = 'Deposit' AND dst.is_fund_transfer
        WHERE t.transaction_type = 'Withdrawal' AND t.is_fund_transfer
          AND t.fund = roles.house AND COALESCE(dst.fund, '') <> roles.house
    ) AS m
    GROUP BY m.month, m.fund

    UNION ALL
    -- Every fund transfer pair (old pairs without a group id match on date,
    -- amount and account), dated by the withdrawal side.
    SELECT 'fund_move', w.month, w.fund, d.fund, NULL, NULL, NULL, NULL, NULL, SUM(w.amount)
    FROM t AS w
    JOIN t AS d
      ON d.is_fund_transfer AND d.transaction_type = 'Deposit'
     AND (d.transfer_group_id = w.transfer_group_id
          OR (w.transfer_group_id IS NULL AND d.transfer_group_id IS NULL
              AND d.transaction_date = w.transaction_date AND d.amount = w.amount
              AND d.account_name = w.account_name
              AND d.fund IS DISTINCT FROM w.fund))
    WHERE w.is_fund_transfer AND w.transaction_type = 'Withdrawal'
    GROUP BY w.month, w.fund, d.fund

    UNION ALL
    SELECT 'other_deposit', t.month, t.fund, NULL, NULL, NULL, NULL, NULL, NULL, SUM(t.amount)
    FROM t
    WHERE t.transaction_type = 'Deposit' AND NOT t.is_fund_transfer
      AND t.income_id IS NULL AND NOT t.is_saved_from
    GROUP BY t.month, t.fund
)
SELECT
    fact,
    month,
    fund::text                                  AS fund,
    to_fund::text                               AS to_fund,
    category::text                              AS category,
    source::text                                AS source,
    payer::text                                 AS payer,
    is_excluded::boolean                        AS is_excluded,
    is_regular::boolean                         AS is_regular,
    amount
FROM facts
