-- One row per income row, with the fund its linked Deposit went into (the
-- trigger writes one for one-time income) and whether that is a repayment
-- into Loans out (money owed to me coming back: never income, s.4).
WITH linked AS (
    SELECT t.income_id,
           MIN(t.fund)                                  AS deposit_fund,
           BOOL_OR(COALESCE(f.is_loans_role_fund, FALSE)) AS into_loans
    FROM {{ ref('stg_transactions') }} AS t
    LEFT JOIN {{ ref('dim_funds') }} AS f ON f.fund = t.fund
    WHERE t.income_id IS NOT NULL
    GROUP BY t.income_id
)
SELECT
    i.income_id,
    l.deposit_fund,
    COALESCE(l.into_loans, FALSE)               AS is_loan_repayment
FROM {{ ref('stg_income') }} AS i
LEFT JOIN linked AS l ON l.income_id = i.income_id
