-- The labelled ledger: one row per source row of income, expense and
-- transactions, amount always positive, plus a movement_kind that says what
-- the money did (MONEY_RULES.md s.2 "Ledger kinds"). Every report filters on
-- movement_kind; no page re-derives it.
--
-- Count each money event once: a ticked expense is expense_paid_by_fund
-- (detail row) and its money is on its linked Withdrawal; a fund transfer has
-- two rows (transfer_side 'from' and 'to') with the same movement_kind, so
-- take one side.
WITH income AS (
    SELECT * FROM {{ ref('int_income_labelled') }}
),
expense AS (
    SELECT * FROM {{ ref('int_expense_labelled') }}
),
tx AS (
    SELECT * FROM {{ ref('int_transactions_labelled') }}
)

SELECT
    'income:' || i.income_id                    AS movement_id,
    'income'::text                              AS source_table,
    i.income_id                                 AS source_id,
    i.income_date                               AS movement_date,
    i.month,
    i.year,
    i.movement_kind,
    i.amount,
    'in'::text                                  AS direction,
    COALESCE(i.deposit_fund, i.fund)            AS fund,
    NULL::text                                  AS from_fund,
    NULL::text                                  AS to_fund,
    NULL::text                                  AS transfer_side,
    NULL::text                                  AS account_name,
    NULL::text                                  AS transfer_to_account,
    NULL::text                                  AS category,
    NULL::text                                  AS travel_category,
    NULL::text                                  AS trip,
    NULL::text                                  AS store_group,
    i.source::text                              AS income_source,
    i.payer::text                               AS payer,
    i.deposit_group,
    FALSE                                       AS is_others_money,
    NULL::int                                   AS expense_id,
    i.income_id                                 AS income_id,
    NULL::uuid                                  AS transfer_group_id
FROM income AS i

UNION ALL

SELECT
    'expense:' || e.expense_id,
    'expense',
    e.expense_id,
    e.expense_date,
    e.month,
    e.year,
    e.movement_kind,
    e.amount,
    'out',
    e.paid_from_fund,
    NULL, NULL, NULL,
    NULL,
    NULL,
    e.category,
    e.travel_category,
    e.trip,
    e.store_group,
    NULL, NULL, NULL,
    FALSE,
    e.expense_id,
    NULL,
    NULL
FROM expense AS e

UNION ALL

SELECT
    'transactions:' || t.transaction_id,
    'transactions',
    t.transaction_id,
    t.transaction_date,
    t.month,
    t.year,
    t.movement_kind,
    t.amount,
    t.direction,
    t.fund,
    t.from_fund,
    t.to_fund,
    t.transfer_side,
    t.account_name,
    t.transfer_to_account,
    COALESCE(t.expense_category, e.category),
    e.travel_category,
    e.trip,
    e.store_group,
    i.source,
    i.payer,
    i.deposit_group,
    t.is_others_money,
    t.expense_id,
    t.income_id,
    t.transfer_group_id
FROM tx AS t
LEFT JOIN expense AS e ON e.expense_id = t.expense_id
LEFT JOIN income AS i ON i.income_id = t.income_id
