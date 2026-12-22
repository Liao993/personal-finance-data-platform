-- The table behind the money metrics (semantic_layer.yml): one row per month,
-- money part and keys. It adds no money rule of its own: it only gives plain
-- names to the facts the Historical and Home marts already hold, so a metric
-- is always "add up one or more parts" and can't disagree with those pages.
--
-- part                    keys                where it shows
-- monthly_earning         source, payer       Historical, Home
-- one_time_investment     source, payer       Home "Investment"
-- one_time_other          source, payer       Home "Other money" (with people_money)
-- people_money            fund                Home "Other money"
-- emergency_cover         fund                Historical Total cash
-- housing_deposit         fund                Housing, from earning
-- non_housing             category            Non-housing, from earning
-- housing_from_funds      fund                Housing, paid from funds
-- non_housing_from_funds  category, fund      Non-housing, paid from funds
-- saved                   fund                Monthly saving, saving rate
-- one_time_saved          fund, source        one-time income put into a fund
-- retirement_moved_in     fund                Retirement card, net fund transfers
-- fund_deposit            fund                Historical "Your funds"
-- fund_withdrawal         fund                Historical "Your funds"
-- home_fund_in            fund                Home, money into a fund
-- home_fund_out           fund                Home, spent from a fund
-- month_with_data         -                   1 per month (average per month)
WITH facts AS (
    SELECT * FROM {{ ref('mart_historical_month_facts') }}
),
home AS (
    SELECT * FROM {{ ref('mart_home_cash_flow_monthly') }} WHERE kind = 'fund_row'
),
funds AS (
    SELECT * FROM {{ ref('dim_funds') }}
),
roles AS (
    SELECT fund_name_for_role('house', 'House')     AS house,
           fund_name_for_role('loans', 'Loans out') AS loans
),
-- Every fund transfer, with the side(s) that are not savings (House, Loans out).
moves AS (
    SELECT f.month, f.fund AS from_fund, f.to_fund, f.amount,
           COALESCE(f.fund, '') IN (roles.house, roles.loans)    AS from_spent,
           COALESCE(f.to_fund, '') IN (roles.house, roles.loans) AS to_spent
    FROM facts AS f
    CROSS JOIN roles
    WHERE f.fact = 'fund_move' AND f.fund IS DISTINCT FROM f.to_fund
),
-- Money moved into House or Loans out counts as taken from the fund it left;
-- a move back gives it back.
spent_moves AS (
    SELECT month, from_fund AS fund, amount FROM moves WHERE to_spent AND NOT from_spent
    UNION ALL
    SELECT month, to_fund, -amount FROM moves WHERE from_spent AND NOT to_spent
),
-- Moves between saving funds: + where it arrived, - where it left.
saving_moves AS (
    SELECT month, to_fund AS fund, from_fund AS other_fund, amount
    FROM moves WHERE NOT from_spent AND NOT to_spent
    UNION ALL
    SELECT month, from_fund, to_fund, -amount
    FROM moves WHERE NOT from_spent AND NOT to_spent
),
parts AS (
    SELECT CASE WHEN NOT f.is_excluded THEN 'monthly_earning'
                WHEN COALESCE(s.is_investment, FALSE) THEN 'one_time_investment'
                ELSE 'one_time_other' END AS part,
           f.month, NULL::text AS fund, NULL::text AS category,
           COALESCE(f.source, '(no source)') AS source,
           COALESCE(f.payer, '(not set)') AS payer, f.amount
    FROM facts AS f
    LEFT JOIN {{ ref('dim_income_sources') }} AS s ON s.source = f.source
    WHERE f.fact = 'income'

    UNION ALL
    SELECT 'emergency_cover', month, fund_name_for_role('emergency', 'Emergency Funds'),
           NULL, NULL, NULL, amount
    FROM facts WHERE fact = 'drawdown'

    UNION ALL
    SELECT CASE WHEN f.fund = roles.house THEN 'housing_deposit' ELSE 'saved' END,
           f.month, f.fund, NULL, NULL, NULL, f.amount
    FROM facts AS f CROSS JOIN roles WHERE f.fact = 'saved'

    UNION ALL
    SELECT CASE fact WHEN 'spending' THEN 'non_housing' ELSE 'non_housing_from_funds' END,
           month, fund, COALESCE(NULLIF(category, ''), 'Others'), NULL, NULL, amount
    FROM facts WHERE fact IN ('spending', 'fund_spending')

    UNION ALL
    SELECT 'housing_from_funds', month, fund, NULL, NULL, NULL, amount
    FROM facts WHERE fact = 'moved_into_house'

    UNION ALL
    SELECT 'one_time_saved', month, fund, NULL, source, NULL, amount
    FROM facts WHERE fact = 'direct_income'

    UNION ALL
    -- Retirement card: moved in from other funds, minus moved back out.
    SELECT 'retirement_moved_in', m.month, m.fund, NULL, NULL, NULL, m.amount
    FROM saving_moves AS m
    JOIN funds AS f ON f.fund = m.fund AND f.fund_type = 'long_term'
    LEFT JOIN funds AS o ON o.fund = m.other_fund
    WHERE o.fund_type IS DISTINCT FROM 'long_term'

    UNION ALL
    -- Historical "Your funds": saving funds only.
    SELECT 'fund_deposit', d.month, d.fund, NULL, NULL, NULL, d.amount
    FROM (SELECT month, fund, amount FROM facts
          WHERE fact IN ('saved', 'direct_income', 'other_deposit')
          UNION ALL
          SELECT month, fund, amount FROM saving_moves) AS d
    LEFT JOIN funds AS f ON f.fund = d.fund
    WHERE COALESCE(f.is_saving_fund, TRUE)

    UNION ALL
    SELECT 'fund_withdrawal', w.month, w.fund, NULL, NULL, NULL, w.amount
    FROM (SELECT month, fund, amount FROM facts WHERE fact = 'withdrawals'
          UNION ALL
          SELECT month, fund, amount FROM spent_moves) AS w
    LEFT JOIN funds AS f ON f.fund = w.fund
    WHERE COALESCE(f.is_saving_fund, TRUE)

    UNION ALL
    SELECT 'people_money', h.month, h.fund, NULL, NULL, NULL, h.amount
    FROM home AS h CROSS JOIN roles
    WHERE h.fund_kind = 'other_deposit' AND COALESCE(h.fund, '') <> roles.loans

    UNION ALL
    -- Home's Sankey: what came into each fund (the monthly House deposit is
    -- housing spending, repayments into Loans out are not income) ...
    SELECT 'home_fund_in', h.month, h.fund, NULL, NULL, NULL, h.amount
    FROM home AS h CROSS JOIN roles
    WHERE h.fund_kind IN ('saved', 'direct_income', 'other_deposit')
      AND COALESCE(h.fund, '') <> roles.loans
      AND NOT (h.fund_kind = 'saved' AND COALESCE(h.fund, '') = roles.house)

    UNION ALL
    -- ... and what was spent from it (giving back others' money is not spending).
    SELECT 'home_fund_out', o.month, o.fund, NULL, NULL, NULL, o.amount
    FROM (SELECT h.month, h.fund, h.amount
          FROM home AS h CROSS JOIN roles
          WHERE h.fund_kind = 'withdrawal'
            AND COALESCE(h.fund, '') NOT IN (roles.house, roles.loans)
          UNION ALL
          SELECT month, fund, amount FROM spent_moves) AS o

    UNION ALL
    SELECT DISTINCT 'month_with_data', month, NULL, NULL, NULL, NULL, 1::numeric
    FROM facts
)
SELECT
    p.part::text                                AS part,
    p.month,
    -- Only on parts that belong to a fund, so other rows don't form a "no fund" group.
    CASE WHEN p.part IN ('monthly_earning', 'one_time_investment', 'one_time_other',
                         'non_housing', 'month_with_data')
         THEN NULL ELSE COALESCE(p.fund, '(no fund)') END AS fund,
    f.fund_type,
    COALESCE(f.is_long_term, FALSE)             AS is_long_term_fund,
    p.category::text                            AS category,
    p.source::text                              AS source,
    p.payer::text                               AS payer,
    p.amount
FROM parts AS p
LEFT JOIN funds AS f ON f.fund = p.fund
