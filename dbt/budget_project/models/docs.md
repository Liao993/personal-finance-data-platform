{# One block per term of MONEY_RULES.md (repo root), quoted with its section.
   Column descriptions reuse them with {{ doc('name') }}, so the dbt docs site
   shows the rule next to the column. A rule change: MONEY_RULES.md and this
   file change in the same PR (tests/test_dbt_project.py checks the list). #}

{% docs monthly_earning %}
**Monthly earning** (MONEY_RULES.md s.1): income **not** ticked "exclude from
monthly", from any source. It pays regular spending and makes the monthly
saving. Every % on Historical is a % of monthly earning.
{% enddocs %}

{% docs one_time_income %}
**One-time income** (s.1): income ticked "exclude from monthly". It goes
straight into a fund (the trigger writes the linked Deposit). Not earning,
never in a %.
{% enddocs %}

{% docs regular_income %}
**Regular income tick** (s.1): only marks recurring vs one-off earning. Separate
from the exclude tick; changes no money rule.
{% enddocs %}

{% docs income_source %}
**Source** (s.1): what kind of money (Salary, Side income, Investment ...;
Admin > Income sources). Its Investment tick makes one-time income
"Investment" on Home.
{% enddocs %}

{% docs income_payer %}
**Payer** (s.1): who paid the income (Admin > Income payers). Changes no number.
{% enddocs %}

{% docs emergency_fund %}
**Emergency fund** (code: drawdown, s.1): withdrawals from the Short-month cover
fund with no linked expense, in practice the automatic
`saved from YYYY MM - adjustment` row written when a month spends more than it
earned. Plain withdrawals (not my money) never count.
{% enddocs %}

{% docs total_cash %}
**Total cash** (s.1): monthly earning + Emergency fund. 100% of the cash-flow
charts.
{% enddocs %}

{% docs regular_spending %}
**Regular spending** (s.1): housing + non-housing, paid from the monthly budget.
{% enddocs %}

{% docs housing %}
**Housing** (s.1, s.4): in Regular spending only the monthly "saved from"
deposit into the House fund. Money moved into House from other funds is housing
*paid from funds*, counted the day it moves in; a move back out cancels it.
{% enddocs %}

{% docs non_housing %}
**Non-housing** (s.1): every expense that counts in the monthly saving: no fund
tick, not a House Sheet row, never category Traveling. Database function
`expense_counts_in_monthly_saving`, also used by the saving triggers.
{% enddocs %}

{% docs paid_from_funds %}
**Paid from funds** (s.1): spending savings paid for: expenses ticked "fund
withdrawal required" (not Traveling, not from House or Loans out), plus money
moved into House by fund transfer, minus any moved back out.
{% enddocs %}

{% docs saved_from %}
**"Saved from YYYY MM" deposit** (s.2): the monthly split written by Monthly
Saving, one Deposit per fund (House included), not a fund transfer. A short
month adds one Withdrawal `saved from YYYY MM - adjustment` from the cover fund.
{% enddocs %}

{% docs monthly_saving %}
**Monthly saving** (s.1): monthly earning - regular spending - the home
deposit, split by each fund's % into "saved from" deposits.
{% enddocs %}

{% docs fund_saving %}
**Fund saving** (s.1): the "saved from" deposits into every fund except House.
Saving rate = fund saving / monthly earning.
{% enddocs %}

{% docs long_term_saving %}
**Long-term saving** (s.1): "saved from" deposits into Medium-term and Long-term
type funds. Withdrawals are never taken off.
{% enddocs %}

{% docs fund_transfer %}
**Fund transfer** (s.2, s.4): a Withdrawal + Deposit pair with
`fund_transfer = TRUE` and the same `transfer_group_id` (old rows: same date,
amount and account). Between saving funds nothing happened (balances only);
into House = housing paid from funds; into Loans out = money lent.
{% enddocs %}

{% docs account_transfer %}
**Account transfer** (s.2): Transfer Out + Transfer In between bank accounts
inside one fund. Only these count for TFSA / RRSP room; they add up to 0 per fund.
{% enddocs %}

{% docs loans_out %}
**Loans out** (s.1, s.4): money other people owe me. Not savings, spending or
income on Historical (left out like travel); Home draws moves into it red.
Left out of Current Saving's total.
{% enddocs %}

{% docs not_my_money %}
**Not my money** (s.1, s.4): plain Deposit / Withdrawal rows
(`others_money = TRUE`), e.g. a damage deposit or a friend's loan. Never
income, spending, saving or Emergency fund; they stay in fund balances.
{% enddocs %}

{% docs travel %}
**Travel** (s.4, s.5): category Traveling is never regular spending (tick or
not). Only Traveling Spending Stats and Home show it; Historical leaves it out.
{% enddocs %}

{% docs trip_days %}
**Trip days** (s.5): estimated, because nobody records them. Expense dates at
most 7 days apart form one block; the trip is the block that touches the trip's
month with the most spending days. Earlier expenses are "booked ahead", later
ones "after the trip". Used only to compare trips: changes no other number.
{% enddocs %}

{% docs house_sheet_row %}
**House Sheet row** (s.2, s.5): an expense with `source_notes = 'House_Sheet'`,
mirrored from the Google Sheet. Only the House Expenses page reads them; never
mixed into Home or Historical.
{% enddocs %}

{% docs card_store_groups %}
**Card store groups** (s.5): which card-reward group an expense falls in,
applied by the database function `store_group_match`. Rules, not data;
analysis only, changes no other number.
{% enddocs %}

{% docs fund_type %}
**Fund type** (intro): Emergency, Short-term, Medium-term, Long-term
(retirement), Family, House, Loans out, Other. Code never uses a fund's name;
it uses the type and the Admin pickers (Trip fund, Short-month cover fund).
House and Loans out are not savings.
{% enddocs %}

{% docs fct_money_movements %}
**The labelled ledger.** One row per row of income, expense and transactions,
amount always positive, with a `movement_kind` that says what the money did
(MONEY_RULES.md s.2 "Ledger kinds"). Pages filter on `movement_kind` instead of
repeating the rules. Count each event once: both rows of a fund transfer carry
the same kind (take one `transfer_side`), and a ticked expense
(`expense_paid_by_fund`) is counted on its linked withdrawal.
{% enddocs %}

{% docs movement_kind %}
**movement_kind**: what one row of money did. The full list with its rule is
MONEY_RULES.md s.2 "Ledger kinds (dbt)"; this column's accepted_values test
and that table are kept the same by tests/test_money_rules_sync.py.
{% enddocs %}

{% docs portfolio_account_cash %}
**Account cash on Portfolio** (s.5 Investment Portfolio): each fund's balance
in accounts ticked "Cash on Portfolio" (e.g. chequing) shows as a read-only
CASH holding, live from Current Saving, for funds ticked "Investment fund"
(House and Loans out are off by default; unticked funds also have no
Investment Strategy). It counts in actual vs target and
Buy / Sell like any holding; nothing is stored or typed by hand.
{% enddocs %}
