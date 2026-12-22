-- Cent residue check (READ-ONLY). Run in pgAdmin as budget_readonly, or
-- ./prod.sh run-sql. Changes nothing.
--
-- Amounts are stored as NUMERIC(10, 2), so every row is whole cents and the
-- Current Saving table adds them exactly. A balance like -0.01 is therefore a
-- real cent in the stored rows, not a display rounding. Until December 2026,
-- Monthly Saving Calculation rounded the retirement and medium-term shares
-- separately, so a month's "saved from" deposits could be a cent more or
-- less than income - regular spending - house deposit. These queries find
-- where a stray cent sits.

-- 1. Account / fund cells of the Current Saving table below 0, or within a
--    dollar of 0 but not 0 (the same sums the page shows, House and Loans
--    out included here).
--    Fix: a cent that belongs to another fund in the same account ->
--    Transactions > Fund Transfer of 0.01 between the two funds, note
--    "rounding fix". A cent that is simply missing -> Transactions >
--    Deposit / Withdrawal of 0.01, note "rounding fix".
SELECT t.account_name,
       t.fund_category,
       SUM(t.amount) AS balance,
       COUNT(*)      AS rows_in_cell,
       MAX(t.date)   AS last_row_date
FROM transactions t
GROUP BY t.account_name, t.fund_category
HAVING SUM(t.amount) < 0
    OR (SUM(t.amount) <> 0 AND ABS(SUM(t.amount)) < 1)
ORDER BY balance;

-- 2. The last 10 rows of each cell found in check 1, newest first, to see
--    which row left the cent (a withdrawal or transfer one cent too big).
--    Fix that row in Admin > Transactions (linked expense rows: edit the
--    expense in Admin > Expenses instead).
WITH odd_cells AS (
    SELECT account_name, fund_category
    FROM transactions
    GROUP BY account_name, fund_category
    HAVING SUM(amount) < 0
        OR (SUM(amount) <> 0 AND ABS(SUM(amount)) < 1)
), ranked AS (
    SELECT t.transaction_id, t.date, t.account_name, t.fund_category,
           t.transaction_type, t.amount, t.fund_transfer, t.expense_id,
           t.source_notes,
           ROW_NUMBER() OVER (PARTITION BY t.account_name, t.fund_category
                              ORDER BY t.date DESC, t.transaction_id DESC) AS n
    FROM transactions t
    JOIN odd_cells c USING (account_name, fund_category)
)
SELECT transaction_id, date, account_name, fund_category, transaction_type,
       amount, fund_transfer, expense_id, source_notes
FROM ranked
WHERE n <= 10
ORDER BY account_name, fund_category, date DESC, transaction_id DESC;

-- 3. Months whose "saved from" rows (fund deposits + house deposit -
--    adjustment withdrawals) differ from income - regular spending by less
--    than a dollar: the old rounding cent. Same sums as the database
--    function resync_month_saving. gap > 0: the month saved a cent too
--    little; gap < 0: a cent too much.
--    Fix (writes, run as the owner, not budget_readonly):
--      SELECT resync_month_saving(DATE 'YYYY-MM-01');
--    It moves the gap into that month's Traveling Funds deposit (or takes it
--    off the funds in the usual order). Or press Rerun Calculation for that
--    month on Monthly Saving Calculation (that redoes the whole split).
WITH months AS (
    SELECT DISTINCT date_trunc('month', date)::date AS month
    FROM transactions
    WHERE source_notes LIKE 'saved from%'
      AND expense_id IS NULL
), inc AS (
    SELECT date_trunc('month', date)::date AS month, SUM(amount) AS income
    FROM income
    WHERE exclude_from_monthly = FALSE
    GROUP BY 1
), spend AS (
    SELECT date_trunc('month', date)::date AS month, SUM(amount) AS spending
    FROM expense
    WHERE expense_counts_in_monthly_saving(exclude_from_monthly, category,
                                           house_category)
    GROUP BY 1
), saved AS (
    SELECT date_trunc('month', date)::date AS month,
           SUM(CASE WHEN transaction_type = 'Deposit' THEN amount
                    ELSE -ABS(amount) END) AS saved
    FROM transactions
    WHERE source_notes LIKE 'saved from%'
      AND expense_id IS NULL
      AND fund_transfer = FALSE
    GROUP BY 1
)
SELECT m.month,
       COALESCE(i.income, 0)   AS income,
       COALESCE(s.spending, 0) AS regular_spending,
       COALESCE(v.saved, 0)    AS saved_incl_house,
       COALESCE(i.income, 0) - COALESCE(s.spending, 0) - COALESCE(v.saved, 0) AS gap
FROM months m
LEFT JOIN inc i   ON i.month = m.month
LEFT JOIN spend s ON s.month = m.month
LEFT JOIN saved v ON v.month = m.month
WHERE COALESCE(i.income, 0) - COALESCE(s.spending, 0) - COALESCE(v.saved, 0) <> 0
  AND ABS(COALESCE(i.income, 0) - COALESCE(s.spending, 0) - COALESCE(v.saved, 0)) < 1
ORDER BY m.month;
