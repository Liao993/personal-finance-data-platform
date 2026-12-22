-- Each income row with its movement_kind (MONEY_RULES.md s.1, s.4).
SELECT
    i.income_id,
    i.income_date,
    i.month,
    i.year,
    i.amount,
    i.source,
    i.payer,
    i.is_one_time,
    i.is_regular,
    i.fund,
    d.deposit_fund,
    CASE
        WHEN d.is_loan_repayment THEN 'loan_repayment'
        WHEN i.is_one_time       THEN 'one_time_income'
        ELSE 'monthly_earning'
    END                                         AS movement_kind,
    -- Home's three deposit kinds (s.5).
    CASE
        WHEN NOT i.is_one_time                  THEN 'Monthly income'
        WHEN COALESCE(s.is_investment, FALSE)   THEN 'Investment'
        ELSE 'Other money'
    END                                         AS deposit_group
FROM {{ ref('stg_income') }} AS i
JOIN {{ ref('int_income_deposits') }} AS d ON d.income_id = i.income_id
LEFT JOIN {{ ref('dim_income_sources') }} AS s ON s.source = i.source
