-- Row conservation: every row of income, expense and transactions is in
-- fct_money_movements exactly once. Returns the rows that are missing or
-- counted twice (0 rows = pass).
WITH src AS (
    SELECT 'income' AS source_table, id AS source_id FROM {{ source('app', 'income') }}
    UNION ALL
    SELECT 'expense', id FROM {{ source('app', 'expense') }}
    UNION ALL
    SELECT 'transactions', transaction_id FROM {{ source('app', 'transactions') }}
),
ledger AS (
    SELECT source_table, source_id, count(*) AS n
    FROM {{ ref('fct_money_movements') }}
    GROUP BY 1, 2
)
SELECT COALESCE(s.source_table, l.source_table) AS source_table,
       COALESCE(s.source_id, l.source_id)       AS source_id,
       COALESCE(l.n, 0)                         AS rows_in_ledger
FROM src AS s
FULL JOIN ledger AS l USING (source_table, source_id)
WHERE s.source_id IS NULL OR COALESCE(l.n, 0) <> 1
