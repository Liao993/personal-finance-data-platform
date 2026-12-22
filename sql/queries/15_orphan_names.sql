-- Names in records that are missing from their pick-list (READ-ONLY). Run in
-- pgAdmin as budget_readonly, or ./prod.sh run-sql. Changes nothing.
--
-- Run it before deploying migration 20261214120000_name_foreign_keys. Each
-- row is a name a record uses that its Admin list does not have (often a
-- typo, extra space or a renamed-outside-Admin item). The migration adds
-- every such name to its list as a HIDDEN item so no record changes; after
-- deploy you can merge it in Admin (Delete > "Move its records to" the right
-- item). No rows = nothing to tidy.

WITH links (child, col, parent, val) AS (
    SELECT 'expense', 'category', 'expense_categories', category FROM expense
    UNION ALL SELECT 'merchant_rules', 'category', 'expense_categories', category FROM merchant_rules
    UNION ALL SELECT 'store_group_rules', 'category', 'expense_categories', category FROM store_group_rules
    UNION ALL SELECT 'expense', 'traveling_category', 'travel_categories', traveling_category FROM expense
    UNION ALL SELECT 'store_group_rules', 'travel_category', 'travel_categories', travel_category FROM store_group_rules
    UNION ALL SELECT 'expense', 'payment_method', 'payment_methods', payment_method FROM expense
    UNION ALL SELECT 'transactions', 'fund_category', 'fund_categories', fund_category FROM transactions
    UNION ALL SELECT 'income', 'fund_category', 'fund_categories', fund_category FROM income
    UNION ALL SELECT 'expense', 'target_fund_category', 'fund_categories', target_fund_category FROM expense
    UNION ALL SELECT 'expense', 'split_fund_category_1', 'fund_categories', split_fund_category_1 FROM expense
    UNION ALL SELECT 'portfolio_holdings', 'fund_category', 'fund_categories', fund_category FROM portfolio_holdings
    UNION ALL SELECT 'transactions', 'account_name', 'accounts', account_name FROM transactions
    UNION ALL SELECT 'transactions', 'transfer_to_account', 'accounts', transfer_to_account FROM transactions
    UNION ALL SELECT 'income', 'deposit_account', 'accounts', deposit_account FROM income
    UNION ALL SELECT 'portfolio_holdings', 'account_name', 'accounts', account_name FROM portfolio_holdings
    UNION ALL SELECT 'income', 'source', 'income_sources', source FROM income
    UNION ALL SELECT 'income', 'payer', 'income_payers', payer FROM income
),
names AS (
    SELECT 'expense_categories' AS list, name FROM expense_categories
    UNION ALL SELECT 'travel_categories', name FROM travel_categories
    UNION ALL SELECT 'payment_methods', name FROM payment_methods
    UNION ALL SELECT 'fund_categories', name FROM fund_categories
    UNION ALL SELECT 'accounts', name FROM accounts
    UNION ALL SELECT 'income_sources', name FROM income_sources
    UNION ALL SELECT 'income_payers', name FROM income_payers
)
SELECT l.parent AS missing_from_list,
       l.child || '.' || l.col AS used_in,
       '"' || l.val || '"' AS name_as_written,
       count(*) AS records
FROM links l
WHERE l.val IS NOT NULL
  AND NOT EXISTS (SELECT 1 FROM names n WHERE n.list = l.parent AND n.name = l.val)
GROUP BY 1, 2, 3
ORDER BY 1, 2, 3;
