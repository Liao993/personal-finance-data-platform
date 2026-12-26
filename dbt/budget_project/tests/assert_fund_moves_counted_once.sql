-- Home and Historical show each fund transfer once: per month their totals
-- equal the withdrawal side of the paired transfers. Two identical transfers on
-- one day are two moves (the seed has such a pair), never four.
WITH expected AS (
    SELECT month, SUM(amount) AS amount
    FROM {{ ref('stg_transactions') }}
    WHERE transaction_id IN (SELECT withdrawal_transaction_id FROM {{ ref('int_fund_transfer_pairs') }})
    GROUP BY month
),
home AS (
    SELECT month, SUM(amount) AS amount FROM {{ ref('mart_home_moves') }}
    WHERE move_type = 'fund' GROUP BY month
),
historical AS (
    SELECT month, SUM(amount) AS amount FROM {{ ref('mart_historical_month_facts') }}
    WHERE fact = 'fund_move' GROUP BY month
)
SELECT month, e.amount AS expected, h.amount AS home, s.amount AS historical
FROM expected AS e
FULL JOIN home AS h USING (month)
FULL JOIN historical AS s USING (month)
WHERE e.amount IS DISTINCT FROM h.amount OR e.amount IS DISTINCT FROM s.amount
