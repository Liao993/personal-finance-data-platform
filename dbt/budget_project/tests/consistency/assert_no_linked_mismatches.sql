-- Consistency check 4: rows of the database view linked_transaction_issues
-- (an expense or income whose linked withdrawal / deposit no longer matches).
SELECT * FROM {{ source('app', 'linked_transaction_issues') }}
