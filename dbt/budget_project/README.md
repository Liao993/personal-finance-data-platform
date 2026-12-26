# dbt reporting layer

The app writes the raw tables (`public` schema). dbt only **reads** them and
builds views in its own schema (`DBT_SCHEMA`, e.g. `dbt_budget`). The report
pages read only the marts, through `app/utils/marts.py` (Stage 5): Current
Saving, Travel, Historical and Home. AI Chat reads
only the semantic layer (below), and the Portfolio page's signals for stock questions.

`MONEY_RULES.md` (repo root) is the business spec. `models/docs.md` quotes it,
one `{% docs %}` block per term, and column descriptions reuse those blocks.

## Layers

| Folder | Prefix | Job | Rule of thumb |
|---|---|---|---|
| `models/sources.yml` | `source('app', ...)` | Declare the raw tables with tests | Only the app and triggers write them |
| `models/staging/` | `stg_` | One view per raw table: rename, cast, flags | No joins, no business rules |
| `models/intermediate/` | `int_` | Fund-transfer pairs, income deposits, one labelled model per raw table (movement_kind rules) | Building blocks, not read by the app |
| `models/marts/core/` | `dim_`, `fct_` | Admin lists as dimensions; `fct_money_movements`, the labelled ledger | Queries of your own, and the marts that have moved onto it (see "The ledger" below) |
| `models/marts/<page>/` | `mart_` | One mart per page: `current_saving/`, `travel/`, `historical/`, `home/`, `portfolio/` | Page-shaped aggregates; Python keeps period maths, %, charts |
| `models/semantic/` | `sem_` | `semantic_layer.yml` (metrics) on two long views of the marts | The only thing AI Chat reads |
| `snapshots/` | | `fund_settings_history`: one dated row per change of a fund's type, %, or order (SCD type 2) | A table in `<schema>_snapshots`, never dropped |

Database functions stay the single source for shared rules: staging calls
`expense_counts_in_monthly_saving()` and the dimensions call
`fund_name_for_role()`, so the triggers (write side) and dbt (read side) can
never disagree.

## Semantic layer (AI Chat)

`models/semantic/semantic_layer.yml` defines each number once: what is added up,
what it can be split by, and how it may be asked for. dbt writes it to
`target/semantic_manifest.json`; MetricFlow (open source, no dbt Cloud) turns
"this metric, these filters" into SQL. It reads the marts, so a metric cannot
disagree with its page unless its definition does.

Each metric's `config.meta` is for the chat: `ask` (what the model reads; leave it
out for a metric that is only a detail line), `words` (words that must lead to
it), `group` and `page` (shown on the page), `details` (extra lines in the answer).

To add a metric:

1. Add it to `semantic_layer.yml` (copy a similar one), then `./dev.sh dbt`.
2. Compare it with its page in `app/jobs/check_chat_numbers.py`, `./dev.sh chat-check`.
3. Add two example questions to `app/modules/money_chat/examples.yml` and other
   wordings to `test_questions.yml`, then `./dev.sh chat-score`.

The chat explains every metric ("how is that calculated?") from its description and
formula, so keep the description plain. A better explanation is a card in
`app/modules/money_chat/knowledge/`.

With dbt-metricflow installed, `mf validate-configs` checks the file and
`mf query --metrics regular_spending --group-by metric_time__year` runs a metric.

## Commands

| Dev (fake seed) | Prod (you) | What |
|---|---|---|
| `./dev.sh dbt` | `./prod.sh dbt` | Rebuild the views + record the fund settings history (`deploy` and `migrate` already do this; run it alone only to refresh by hand) |
| `./dev.sh dbt-test` | `./prod.sh dbt-test` (monthly check; also at the end of deploy) | Run every test; on your data failures are warnings with the rows kept in `<schema>_dbt_test__audit` |
| `./dev.sh dbt-docs` | | Docs site with the lineage graph on http://localhost:8081 |

`./dev.sh migrate`, `./prod.sh migrate` and `./prod.sh deploy` drop the dbt
**views** before applying migrations (`db/drop_dbt_views.sql`, views only,
never a table) and rebuild them with dbt afterwards. So a migration never
needs to drop a dbt view by hand.

## The ledger: fct_money_movements

One row per row of income, expense and transactions, amount always positive,
plus a `movement_kind` (29 kinds, listed with their rule in MONEY_RULES.md s.2
"Ledger kinds"). Count each event once: both rows of a fund transfer carry the
same kind (take one `transfer_side`), and a ticked expense
(`expense_paid_by_fund`) is counted on its linked withdrawal.

```sql
-- Example: spending paid from funds per year and category
SELECT year, category, SUM(amount)
FROM dbt_budget.fct_money_movements
WHERE movement_kind = 'fund_paid_spending'
GROUP BY 1, 2 ORDER BY 1, 3 DESC;
```

## Tests

- Generic tests in each `schema.yml` and in `sources.yml` (keys unique and not
  null, accepted values).
- dbt unit tests (`models/intermediate/unit_tests.yml`): made-up rows in, the
  expected movement_kind out, one case per rule. `dbt test --select "test_type:unit"`.
- Consistency checks in `tests/consistency/` (from `consistency_check.sql` and
  `fund_balance_check.sql`): month saving adds up, no negative "saved from"
  deposit, no unlinked withdrawal, no linked mismatch, every fund transfer
  paired, withdrawal signs. Check 5 (moves into House) is a list:
  `analyses/moves_into_house.sql` (`dbt compile`, then paste into pgAdmin).
- Singular tests in `tests/`: `assert_ledger_keeps_every_row` (every source row
  in the ledger exactly once); `assert_fund_moves_counted_once` (Home and
  Historical show each fund transfer once); `assert_seed_has_every_kind` (CI only).
- Severity: **error** in CI (`target: ci`, the fake seed must be clean),
  **warn** everywhere else (fix your data by hand; a deploy is never blocked).
- `tests/test_dbt_project.py` (pytest) checks that dbt is pinned, every model
  is documented and every `doc()` block exists; `tests/test_money_rules_sync.py`
  checks MONEY_RULES.md, the accepted_values list and the SQL name the same kinds.

dbt is pinned in `requirements.txt` (`dbt-core`, `dbt-postgres`); upgrade both
in their own PR.
