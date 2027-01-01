# CLAUDE.md

Personal finance app: Streamlit + PostgreSQL + dbt, Docker Compose. Code only:
real data lives only in the owner's local prod volume and backups.

## Data and security (must follow)

- Never read, print or ask for real data or secrets: `.env*` (except
  `.env.example`), `service/`, `backups/`, `dbt/profiles.yml`, `.streamlit/secrets.toml`.
- Never open a real statement, in testing or production, also not through the owner's
  computer. Test only with invented ones (`tests/fake_statements.py`).
- Never run `./prod.sh` or touch the `budget_prod` project, `budget_db` or
  `budget_streamlit` containers. Only the owner touches production.
- Test on the dev stack only: `./dev.sh up` / `./dev.sh restart` (Postgres
  :5433, app :8502, fake seed `db/seed/dev_seed.sql`).
- Never commit real data (dumps, real account names, amounts, personal paths,
  prod row ids). One-off prod data fixes are not migrations: describe them for
  the owner.

## Money rules

The full rules document (`MONEY_RULES.md`) is private. Here the rules are in
`dbt/budget_project/models/docs.md` and the dbt tests: read them before changing any
report or money logic, and update them in the same PR when the owner agrees a rule change.

## Layout

- Docs: `README.md` = short public overview, `ENGINEERING.md` = details (update their numbers and
  architecture when they change), `RUNBOOK.md` = owner's run/deploy/backup steps.
- `app/`: `pages/` UI, `modules/` page parts (`modules/settings/` = Admin page lists), `backend/` DB access,
  `models/` Pydantic, `utils/` (`money_rules.py`, `funds.py`, `marts.py` reads the dbt marts).
- `db/migrations/` dbmate (only schema source; never edit a merged one; convert
  rows safely: add, backfill, enforce). New: `./dev.sh new-migration <name>`.
- `dbt/budget_project/` read side (views in `DBT_SCHEMA`): `staging/` stg_*,
  `intermediate/` int_*, `marts/core/` dim_*/fct_money_movements,
  `marts/<page>/` mart_* = the only report SQL the pages read. `semantic/` = metrics (MetricFlow,
  no dbt Cloud), the only thing AI Chat reads. See its README.
- `app/modules/money_chat/` AI Chat: `route.py` decides who answers: rules read dates/names, a local
  model only picks a metric (never SQL, amounts or cloud AI); `knowledge/*.yml` = explanation cards,
  shown word for word (a changed money rule changes its card); `records.py` single rows; `stocks.py`
  EPS / P/E / buy signals and `portfolio.py` value / gain / targets from `load_signals()`. `look.py` cards/CSS, `short_sql.py` + `how.py` the readable SQL. `forecast.py` estimates, `market.py` public
  Bank of Canada rates (`jobs/get_market_data.py`). Conversations, buttons, notes: `chat_*` tables
  (`backend/chat_backend.py`); saved answers = JSON of the classes in `saved.py`. After a change: `./dev.sh chat-check`, `./dev.sh chat-score`.
- `app/modules/upload_pdf/reader/` card statement PDFs: one reader for every card (no bank
  names), checked against printed totals; local AI only for unclear lines, offline.
- `etl/` house Sheet sync. `tests/` pytest. `sql/queries/` saved read-only queries.
- `.claude/`: `settings.json` (deny list + hooks), `hooks/` (guard_prod blocks prod/secrets,
  ruff after edits), `skills/` (this app's: new-migration, pre-pr-check; the feature
  workflow: project-plan, feature-plan, feature-build, feature-review), `agents/`.

## Conventions

- Money: `NUMERIC`/`Decimal`, never float, for stored values.
- List names link by foreign key ON UPDATE CASCADE / ON DELETE RESTRICT; a new
  list-name column gets one plus an entry in `NAME_COLUMNS` (settings_backend.py).
- dbt only reads `source('app', ...)`; every model is a view with a
  `schema.yml` description. Migrations never drop dbt views by hand (dev.sh /
  prod.sh do it, then rebuild). dbt pinned in requirements.txt.
- Before a PR: `ruff check --select E9,F63,F7,F82 .`, `pytest`, and for db/dbt
  changes `dbt build` on the dev seed (`./dev.sh dbt-test`).
- CI runs on PRs and pushes to `main` and stays slim: `ci.yml` lint +
  pytest + secret scan; `database.yml` only for `db/`, `dbt/`, `scripts/ci/`;
  `docker.yml` only for Dockerfile / requirements.
- One short-lived branch per change -> PR into `main` (no `development`
  branch). `main` is what `./prod.sh deploy` runs. PR descriptions end with
  "Your steps" for the owner.
