# Ad hoc SQL with pgAdmin (read-only)

The app's pages cover entering, browsing, editing and deleting records (Admin).
Admin's Income, Transactions and Expenses tabs also filter (is / is not,
contains / does not contain), group by one or two fields and download the
result as CSV, so try them first.
For questions the pages don't answer, query the database directly with
pgAdmin (included in Docker Compose) or DBeaver, logged in as the
**read-only user** `budget_readonly`.

`budget_readonly` can read every table and view (app tables and dbt models,
including ones added later). It cannot insert, update, delete, truncate or
create anything, so a mistyped query can never change your data. Every
transaction is also read-only, and a query stops after 2 minutes.

Fix data on the Admin page. A one-off fix that the app can't do is a SQL file
you run with `./prod.sh run-sql FILE` (it backs up first), never through this
login.

## 1. Set the password (once per computer)

Add a password to the env file, different for dev and prod. Keep the prod one
in your password manager.

```bash
# .env.prod  (or .env.dev)
READONLY_DB_PASSWORD=a-long-random-password
```

Then apply it. The scripts also re-apply the user's rights after every migrate,
deploy and restore.

```bash
./prod.sh migrate      # or ./dev.sh migrate
```

An empty `READONLY_DB_PASSWORD` turns the login off (the user still exists).

## 2. Connect pgAdmin

1. Open pgAdmin: production http://localhost:5051, dev http://localhost:5050
   (only reachable from this computer). Log in with `PGADMIN_DEFAULT_EMAIL` /
   `PGADMIN_DEFAULT_PASSWORD` from the env file.
2. **Register > Server**.
   - General > Name: `Finance (read-only)`
   - Connection > Host: `db`, Port: `5432`
   - Maintenance database: `POSTGRES_DB` from the env file (`budget_db` by default)
   - Username: `budget_readonly`, Password: `READONLY_DB_PASSWORD`
3. Save, then open **Tools > Query Tool** on the database.

Use the admin user (`POSTGRES_USER`) in pgAdmin only when you really mean to
change something, and keep it as a separate, clearly named server.

### DBeaver (optional)

Dev: host `localhost`, port `5433`, same user and password. The prod database
has no port open on your computer, so use pgAdmin for prod.

## 3. Page numbers: query the dbt marts

The numbers on the report pages come from dbt views in the `dbt_budget`
schema (`DBT_SCHEMA`), and `budget_readonly` can read them. To check a page,
query its mart instead of re-writing the rules in SQL:

| Page | Mart |
|---|---|
| Home | `mart_home_cash_flow_monthly`, `mart_home_moves` |
| Historical Stats | `mart_historical_month_facts`, `mart_spending_category_monthly` |
| Current Saving (fund and account balances) | `mart_current_saving_balances` |
| Travel Stats (trip totals, who paid) | `mart_travel_trips`, `mart_travel_trip_expenses` |
| Investment Portfolio (account cash) | `mart_portfolio_account_cash` |
| Every money movement, labelled | `fct_money_movements` |

```sql
SELECT * FROM dbt_budget.mart_current_saving_balances;
```

## 4. Saved queries

Keep queries you run more than once as `.sql` files in
[`sql/queries/`](queries/). They are code, not data: they hold no
amounts, names or results, so they are safe to commit.

| File | Answers |
|---|---|
| `01_income_by_year.sql` | Every income row with its year's total |
| `02_expenses_by_category_per_year.sql` | Spending per year and category, totals with and without House |
| `03_regular_expenses.sql` | Day-to-day expenses with yearly Grocery, Donation and total |
| `04_house_expenses.sql` | House costs grouped (mortgage, bills, repairs, tax) with yearly totals |
| `06_grocery_by_store.sql` | Grocery spending per year and store (stores from Admin > Stores) |
| `07_spending_by_payment_method.sql` | Spending per card and month |
| `10_withdrawals_by_fund.sql` | Withdrawals with fund totals and the trip they paid for |
| `11_deposits_and_transfers.sql` | Deposits and transfers with fund totals |
| `12_trip_names_to_fix.sql` | Trips whose name is not Place-MMYYYY (e.g. Vancouver-102026) |
| `13_historical_year_check.sql` | Historical Stats per year (income, drawdown, housing, non-housing, fund saving) to compare with your own numbers |
| `14_cent_residue_check.sql` | Stray cents: Current Saving cells below $0 or a few cents off, their last rows, and months whose saving split is a cent off (with fixes) |
| `15_orphan_names.sql` | Names records use that are missing from their Admin list (category, travel category, payment method, fund, account, income source, payer). Run before deploying the name foreign keys |

These were the built-in buttons of the old Statement Viewer page.

Tips:

- Open a file in pgAdmin's Query Tool (**Open File**, or paste it), run with F5.
  Use **Save results to file** to download a result as CSV.
- Find categories and funds through their keys, not their names
  (`expense_categories.chart_key`, `fund_categories.role`), so renaming them on
  the Admin page doesn't break a query. `03_regular_expenses.sql` shows how.
- Start each file with a comment that says what it answers.
- Name new files `NN_what_it_answers.sql` and add a line to the table above.
- Never save query **results** in the repository: they contain your real data.
