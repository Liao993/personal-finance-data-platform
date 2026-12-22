-- Investment Portfolio: account cash per fund (MONEY_RULES.md s.5 "Investment
-- Portfolio", account cash). Each fund's balance in every account ticked
-- "Cash on Portfolio" (Admin > Accounts), for funds ticked "Investment fund"
-- (Admin > Funds). Same balances as Current Saving
-- (mart_current_saving_balances), so recording a move out of the account
-- changes it at once. The page shows these as read-only CASH holdings in the
-- asset class ticked on Investment Strategy; nothing is stored.
WITH cash_class AS (
    SELECT name AS asset_class
    FROM {{ source('app', 'asset_classes') }}
    WHERE portfolio_cash
)
SELECT
    b.fund,
    b.account_name,
    a.account_type,
    (SELECT asset_class FROM cash_class LIMIT 1)  AS asset_class,
    b.balance
FROM {{ ref('mart_current_saving_balances') }} AS b
JOIN {{ ref('dim_accounts') }} AS a ON a.account_name = b.account_name
JOIN {{ ref('dim_funds') }}    AS f ON f.fund = b.fund
WHERE a.portfolio_cash
  AND f.is_investment_fund
  AND b.balance <> 0
