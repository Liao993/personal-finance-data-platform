-- One row per account. Accounts that are inactive or not ticked "Show in
-- summary" are summed into one "Other accounts (not in summary)" column on
-- Current Saving (MONEY_RULES.md s.5).
SELECT
    a.id                                        AS account_id,
    a.name                                      AS account_name,
    COALESCE(NULLIF(trim(a.display_name), ''), a.name) AS display_name,
    a.account_type,
    a.sort_order,
    a.is_active,
    a.show_in_summary,
    a.is_default_spending,
    -- Its fund balances show as CASH rows on Investment Portfolio.
    a.portfolio_cash,
    (a.is_active AND a.show_in_summary)         AS is_in_summary,
    CASE WHEN a.is_active AND a.show_in_summary
         THEN COALESCE(NULLIF(trim(a.display_name), ''), a.name)
         ELSE 'Other accounts (not in summary)'
    END                                         AS summary_label
FROM {{ source('app', 'accounts') }} AS a
