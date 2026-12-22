-- Consistency check 5 (a list to look at, not pass / fail): money moved into
-- or out of the House fund by fund transfer. Counts as housing paid from
-- funds on Home and Historical (MONEY_RULES.md s.4).
-- Run: dbt compile --select moves_into_house, then paste
-- target/compiled/.../moves_into_house.sql into pgAdmin (budget_readonly).
SELECT withdrawal_date, from_fund, to_fund, move_type, amount
FROM {{ ref('int_fund_transfer_pairs') }}
WHERE move_type IN ('move_into_house', 'move_out_of_house')
ORDER BY withdrawal_date
