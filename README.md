# Personal Finance Data Platform

![Python](https://img.shields.io/badge/Python-3776AB.svg?style=for-the-badge&logo=python&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1.svg?style=for-the-badge&logo=postgresql&logoColor=white)
![dbt](https://img.shields.io/badge/dbt-FF694B.svg?style=for-the-badge&logo=dbt&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED.svg?style=for-the-badge&logo=docker&logoColor=white)
![GitHub Actions](https://img.shields.io/badge/GitHub%20Actions-2088FF.svg?style=for-the-badge&logo=githubactions&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-FF4B4B.svg?style=for-the-badge&logo=streamlit&logoColor=white)

An end-to-end data platform I built and run every month for my own household
finances: ingestion from bank PDFs, forms and a Google Sheet into PostgreSQL,
a tested **dbt** modelling layer (staging → intermediate → dimensional ledger →
page marts), dashboards in Streamlit, and the engineering around it that a team
would expect: versioned migrations, separate dev and prod environments, CI on
every pull request, backups with verified restore, and written business rules.

It is a real production system with one very demanding stakeholder (me), not a
notebook demo. Real data never leaves my computer: this repository holds code,
a fake seed and documentation only.

## Demo (73 seconds)

[![Demo: a statement upload, dbt lineage, the cash flow page and the AI chat](media/demo.gif)](media/demo.mp4)

**[Watch the full video](media/demo.mp4)** (no sound, captions on screen). It was recorded on
the running app with the fake seed of this repository; loading times are cut.

## Where to look

| If you are hiring for | Start here |
|---|---|
| **Data engineering** | [Migrations](db/migrations), [PDF statement reader](app/modules/upload_pdf/reader), [Google Sheet ETL](etl), [CI workflows](.github/workflows), [runbook](RUNBOOK.md) |
| **Analytics engineering** | [dbt project](dbt/budget_project), [money rules spec](MONEY_RULES.md), [semantic layer](dbt/budget_project/models/semantic/semantic_layer.yml), [consistency tests](dbt/budget_project/tests/consistency) |
| **AI engineering** | [AI Chat](app/modules/money_chat), [who answers what](app/modules/money_chat/route.py), [explanation cards](app/modules/money_chat/knowledge), [evaluation](app/jobs/score_chat.py) and [number check](app/jobs/check_chat_numbers.py) |

## At a glance

| | |
|---|---|
| **Sources** | Card statement PDFs (any layout: one rule-based reader, checked against printed totals), manual Streamlit forms, a Google Sheet (house costs), live market prices, the Bank of Canada's open API |
| **Storage** | PostgreSQL 14, 30+ tables, triggers for linked records, foreign keys on every pick-list name, `NUMERIC` money |
| **Schema changes** | 50 versioned [dbmate](https://github.com/amacneil/dbmate) migrations, the only source of the schema |
| **Transformation** | dbt (1.11, Postgres): 28 models in 4 layers, 1 SCD type 2 snapshot, docs blocks generated from the business rules |
| **Data quality** | dbt generic + unit + singular tests (row conservation, reconciliation checks): 125 data tests, 6 unit tests and 727 pytest tests |
| **CI** | 3 GitHub Actions workflows: lint + tests + secret scan, migrations + `dbt build` on a throwaway Postgres, Docker image build |
| **Ops** | Docker Compose dev/prod stacks, scripted deploy, scheduled backups with checksums, a weekday price + EPS job with an e-mailed buy report and a monthly savings report as an AES-256 encrypted PDF (credentials in macOS Keychain only), one-command setup on a new computer |
| **AI** | Offline chat on a dbt semantic layer: small local models pick a metric or find an explanation, never write SQL or amounts; scored with fixed question sets |
| **Delivery** | More than 200 small pull requests in my private working repository, each with a written description. This repository is the public copy: same code, fake data, clean history |

## The business problem

My savings goals (retirement, house, travel, emergency, medium-term) are
spread across several bank accounts, and one account often holds money for
several goals. Spending arrives from card statements, cash and a shared house
spreadsheet. A spreadsheet could not answer the questions I care about without
a monthly reconciliation project:

- How much did I really spend this year, and how much of it came from savings?
- How much is in each fund right now, whatever account it sits in?
- What share of my earnings went to each goal, month by month?

So the platform models money by **fund (purpose)**, not by bank account, and
the money rules are written down first ([MONEY_RULES.md](MONEY_RULES.md)) and
tested.

## Architecture

```mermaid
flowchart LR
    subgraph Sources
        PDF[Bank statement PDFs]
        FORM[Streamlit input forms]
        SHEET[Google Sheet: house costs]
        PRICE[Market prices API]
        BOC[Bank of Canada open API]
    end

    subgraph Ingestion["Ingestion (Python)"]
        PARSE[Layout-independent PDF reader<br/>+ total check, local AI fallback<br/>+ human review step]
        VALID[Pydantic validation]
        ETL[Sheet sync: preview, then apply<br/>exactly that preview]
    end

    subgraph Postgres["PostgreSQL (write side)"]
        RAW[(Raw tables<br/>income, expense, transactions,<br/>lists, portfolio)]
        TRIG[Triggers keep linked<br/>fund withdrawals in sync]
    end

    subgraph dbt["dbt (read side, views)"]
        STG[staging: stg_*]
        INT[intermediate: int_*<br/>pairing + labelling rules]
        CORE[core: dim_* +<br/>fct_money_movements]
        MART[marts: page-shaped]
        SEM[semantic layer: metrics<br/>MetricFlow writes the SQL]
        SNAP[(snapshot: fund settings<br/>history, SCD2)]
    end

    APP[Streamlit dashboards<br/>Home, Historical, Current Saving, Travel]

    CARDS[Rule cards<br/>money rules, investing, how-to]
    CHAT[AI Chat<br/>local models pick a metric<br/>or find a card]

    PDF --> PARSE --> VALID --> RAW
    FORM --> VALID
    SHEET --> ETL --> RAW
    PRICE --> RAW
    BOC --> RAW
    RAW --- TRIG
    RAW --> STG --> INT --> CORE --> MART --> APP
    STG --> MART
    INT --> MART
    MART --> SEM --> CHAT
    CARDS --> CHAT
    RAW --> SNAP
```

Data flows one way. The app and database triggers write the raw tables; dbt
only reads them and builds views in its own schema; the report pages read only
the marts. Python keeps presentation work (period selection, percentages,
charts), so every number on a page traces back to one SQL model.

## Analytics engineering: the dbt layer

Details: [dbt/budget_project/README.md](dbt/budget_project/README.md).

| Layer | Models | Job |
|---|---|---|
| `staging/` | `stg_income`, `stg_expense`, `stg_transactions` | One view per raw table: rename, cast, flags. No joins, no business rules |
| `intermediate/` | `int_*_labelled`, `int_fund_transfer_pairs`, `int_income_deposits`, ... | Pair the two sides of a fund transfer, label each row with its `movement_kind` |
| `marts/core/` | `dim_funds`, `dim_accounts`, `dim_date`, ..., **`fct_money_movements`** | Conformed dimensions and the ledger: one row per money event, 29 labelled kinds, amount always positive |
| `marts/<page>/` | `mart_home_cash_flow_monthly`, `mart_historical_month_facts`, `mart_current_saving_balances`, `mart_travel_trips`, `mart_travel_insights`, `mart_portfolio_account_cash`, ... | Page-shaped aggregates; the only SQL the dashboards read |
| `semantic/` | `sem_money_parts`, `sem_travel`, `semantic_layer.yml` | The metrics AI Chat may answer with, defined once and compiled by MetricFlow |
| `snapshots/` | `fund_settings_history` | SCD type 2 history of each fund's type, % of saving and order |

Design choices worth calling out:

- **Business rules as a spec, not tribal knowledge.** [MONEY_RULES.md](MONEY_RULES.md)
  defines every money term (what counts as spending, saving, a fund-paid
  expense, money that is not mine). `models/docs.md` quotes it, column
  descriptions reuse those blocks, and a pytest check fails if the rules file,
  the dbt `accepted_values` list and the SQL ever name different movement kinds.
- **One labelled ledger, pages moving onto it.** `fct_money_movements` holds
  every money event once, and a test proves no row is lost. So far one
  Historical chart (spending by category) aggregates it; the other page marts
  read staging and the intermediate models. Moving Home and Historical onto the
  ledger is on the roadmap.
- **Shared rules live once.** Where the write side (triggers) and the read side
  (dbt) need the same rule, both call the same database function.
- **Views everywhere.** A few thousand rows a month do not need tables; views
  are always fresh and need no refresh job. Migrations drop the dbt views first
  and dbt rebuilds them after, so a column change is never blocked.

## Data quality and testing

| Check | Tool | Runs where |
|---|---|---|
| Keys unique and not null, accepted values, relationships | dbt generic tests | CI on the fake seed, and monthly on real data (`./prod.sh dbt-test`) |
| One rule in, one `movement_kind` out (made-up rows) | dbt unit tests | CI |
| Every source row lands in the ledger exactly once | dbt singular test | CI and monthly |
| Reconciliation: month saving adds up, every fund transfer is paired, no unlinked withdrawal, withdrawal signs | dbt singular tests (`tests/consistency/`) | CI and monthly |
| Python logic: money rules, parsers, validation, filters, ETL sync plan | pytest (`tests/`, no database needed) | CI on every pull request, and locally before a PR |
| Migrations apply cleanly from empty, dbt rebuilds after a migration | shell + SQL in `scripts/ci/` | CI when `db/` or `dbt/` changes |

On the fake seed a failing dbt test fails CI. On real data the same tests run
as warnings and keep the failing rows in an audit schema, so a data problem is
listed for a manual fix but never blocks a deploy.

## Data engineering decisions

- **Versioned, forward-only migrations.** Every schema change is a dbmate file
  applied exactly once per database; existing rows are converted safely
  (add, backfill, then enforce). Dev, prod and CI build from the same folder.
- **Integrity in the database, not only in the app.** Triggers create and
  re-sync the fund withdrawal linked to an expense; foreign keys with
  `ON UPDATE CASCADE` let a category be renamed everywhere in one statement;
  a unique index stops the same statement line being loaded twice.
- **Idempotent, reviewable ETL.** The Google Sheet sync shows a preview of what
  would change, then applies only if the sheet and database still match that
  exact preview. PDF imports go through a human review table before loading.
- **Dev/prod separation by design.** Separate Compose projects, ports and
  volumes; the fake seed refuses to run on any database not marked as
  development, so test data can never overwrite real data.
- **Operations a team could hand over.** Scripted deploy (backup, pull, build,
  migrate, start, dbt), scheduled backups with checksums and a second copy,
  restore in one transaction, a one-command rebuild on a new computer, and a
  read-only database role for ad hoc SQL. See [RUNBOOK.md](RUNBOOK.md).
- **Security and privacy.** Secrets and data are git-ignored, CI runs a secret
  scan on every PR, and the AI assistant used for development is blocked from
  reading env files, backups and production containers
  (`.claude/settings.json`).
- **Cost-aware CI.** Workflows run on pull requests only, with path filters
  and cancellation of stale runs, to stay inside the free Actions minutes.

## AI engineering decisions

- **Governed AI, not free-form text-to-SQL.** The chat page answers from a dbt
  semantic layer (`models/semantic/semantic_layer.yml`, dbt Core + MetricFlow,
  no dbt Cloud). A small model on the owner's computer (Qwen3-1.7B, offline) may only choose one
  metric from a closed list; plain rules read the dates and names, MetricFlow
  writes the SQL, and code writes the sentence, so the model can pick the wrong
  metric but never state a made-up amount. EPS, P/E and buy signal questions are
  read by rules and repeat the Portfolio page's own signal; so do portfolio value,
  gain, distance from the targets, and how to split new money over them.
- **Estimates that admit their error.** "How much will I spend on groceries next
  year?" tries two simple rules on the owner's own past months, uses the one that
  was less wrong, and shows its average miss.
- **Public data in, no private data out.** Interest rate, inflation and US dollar
  questions use Bank of Canada data that a job downloads into Postgres and dbt
  models; the request names four public series and a date, and a question never
  goes online.
- **Retrieval that shows its source.** "How is my retirement saving calculated in
  2025?" is matched by meaning (a 67 MB embedding model, offline) to one of 58
  written cards, and the card is shown word for word with its source, never
  rewritten by a model. A worked example with real numbers comes from the
  semantic layer and must add up to the cent (240 of 240 in `chat-check`). Below
  a similarity threshold the chat says it does not know.
- **Conversations as state, not as a prompt.** Every answer keeps its request
  (number, names, period, view); "and in 2024?" or "show me the records" changes
  only what it says. That works for as many turns as you like and costs no time.
  Up to five conversations are kept in Postgres (answers as typed JSON, never
  pickle), with suggested follow-ups, own question buttons, own notes, and a
  thumbs up/down that lists what to improve.
- **AI that is measured.** `chat-check` compares every chat number with the
  number on its dashboard (831 of 831 equal on the fake seed). `chat-score` runs
  questions the models never see as examples: 37 of 39 right for numbers, 23 of 25
  for explanations asked in new words (16 of 25 before the cards were improved with
  them), 47 of 47 follow-ups. Names are invented and the questions are written by the
  developer, so real wording may score lower. Ideas that scored worse were dropped:
  examples picked per question (35 of 40 and slower) and an embedding model ten times
  larger (no better, nine times slower).
- **Hybrid PDF extraction, fully offline.** One reader finds the date and amount
  columns of any card statement from their position on the page, then reconciles
  the rows with the printed totals, so a layout change is caught instead of
  silently losing rows. A row whose shop seems to be printed on another line gets
  a warning, because a total cannot show that. Only lines the rules cannot place go to a small local
  model (Qwen2.5-1.5B through llama.cpp, offline), and a row it returns is kept
  only if its amount and words are printed together on the statement.

## Skills demonstrated

| Analytics engineering | Data engineering | AI engineering |
|---|---|---|
| Dimensional modelling (facts, conformed dimensions, SCD2 snapshot) | Multi-source ingestion: PDF parsing, forms, Google Sheets API, price API | Local LLM inference (llama.cpp), pinned by checksum, offline |
| dbt layering, docs, generic/unit/singular tests | PostgreSQL schema design, triggers, functions, constraints | Constrained choice from a closed metric list, no free-form text-to-SQL |
| Metric definitions written down and enforced by tests | Versioned migrations and safe data conversion | Embedding search over written cards, with a "don't know" threshold |
| Reconciliation checks between write and read sides | Docker Compose environments, deploy and backup automation | Conversation state as typed data, not as a growing prompt |
| Dashboards built on marts, with traceable numbers | CI/CD with GitHub Actions, secret scanning | Evaluation: question sets, number checks, rejected ideas written down |
| Stakeholder rules turned into a spec (MONEY_RULES.md) | Idempotent, reviewable ETL; data privacy by design | Rules first, model second, human review last (PDF reader) |

## Repository layout

```text
app/          Streamlit app: pages/, modules/ (page parts), backend/ (DB access),
              models/ (Pydantic), utils/ (marts.py reads the dbt marts)
db/           migrations/ (dbmate, the only schema source), seed/dev_seed.sql (fake data)
dbt/          budget_project/: staging, intermediate, marts, semantic, snapshots, tests
etl/          Google Sheet house-cost sync (extract, transform, preview/apply load)
sql/queries/  saved read-only queries for ad hoc analysis
tests/        pytest suite (no database needed)
media/        demo video
scripts/      backup scripts and CI checks
.github/      CI workflows
```

## Run it locally with fake data

Needs Docker and git.

```bash
cp .env.example .env.dev      # fill in local passwords
./dev.sh up                   # Postgres on :5433, app on http://localhost:8502, fake seed
./dev.sh dbt                  # build the dbt views
./dev.sh dbt-test             # run every dbt test
./dev.sh dbt-docs             # dbt docs and lineage graph on http://localhost:8081
pytest -q                     # Python tests
```

Production operations (deploy, backups, restore, new computer) are in
[RUNBOOK.md](RUNBOOK.md).

## What I learned

- Writing the business rules down first (and testing against them) removed
  most of the "why do these two pages disagree" bugs.
- Moving report logic out of Python into dbt marts made every number
  traceable and testable, and made the pages much thinner.
- Treating a personal project like a team project (small PRs, CI, migrations,
  a runbook) is what made it safe to change while I depend on it every month.

## Roadmap

- Home and Historical marts onto `fct_money_movements`, so each rule is written once
- Portfolio holdings into the dbt layer
- Incremental models if history grows past what views handle comfortably
- A separate conversational-analytics project on top of the governed marts
