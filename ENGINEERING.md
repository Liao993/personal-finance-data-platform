# Engineering details

This document explains how the platform is designed, which trade-offs were made, and how
its results are verified. For a short overview, see the [README](README.md). To run or
operate it, see the [runbook](RUNBOOK.md).

**Contents:** [Problem](#the-problem) · [Architecture](#architecture) ·
[Data model](#data-model) · [Data engineering](#data-engineering-decisions) ·
[Data quality](#data-quality) · [AI engineering](#ai-engineering) ·
[Security](#security-and-privacy) · [Delivery and operations](#delivery-and-operations) ·
[Limitations](#known-limitations-and-next-steps)

## The problem

Savings goals such as retirement, a house, travel and emergencies are spread over several
bank accounts, and one account often holds money for several goals. Spending arrives from
card statements, cash and a shared house spreadsheet. Three questions needed manual
reconciliation every month:

- How much was really spent this year, and how much of it came from savings?
- How much is in each fund right now, whichever account holds it?
- What share of earnings went to each goal, month by month?

The platform therefore models money by **fund (its purpose)** instead of by bank account.
The business rules were written down before the models, and automated tests enforce them.
The full rules document (`MONEY_RULES.md` in code comments) is private and not part of this
repository.

## Architecture

```mermaid
flowchart LR
    subgraph Sources
        PDF[Bank statement PDFs]
        FORM[Web forms in Streamlit]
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

Data flows in one direction:

1. **Write side.** The application and database triggers write the raw tables in PostgreSQL.
2. **Transformation.** dbt reads the raw tables and builds views in its own schema.
3. **Read side.** Report pages read only the marts, and the AI chat reads its amounts through the
   semantic layer. Python handles presentation: period selection, percentages and charts.

As a result, a number on a report page can be traced back to one SQL model.

| Area | Technology |
|---|---|
| Ingestion | Python, Pydantic validation, PDF reader, Google Sheets API, market price and Bank of Canada APIs |
| Storage | PostgreSQL 14, 30+ tables, 50 versioned [dbmate](https://github.com/amacneil/dbmate) migrations |
| Transformation | dbt 1.11: 28 models in 4 layers, one SCD type 2 snapshot, MetricFlow semantic layer |
| Presentation | Streamlit |
| AI | Small local models through llama.cpp, offline |
| Delivery | Docker Compose, GitHub Actions, separate development and production stacks |

## Data model

| Layer | Main models | Responsibility |
|---|---|---|
| `staging/` | `stg_income`, `stg_expense`, `stg_transactions` | One view per raw table: rename, cast, add flags. No joins and no business rules |
| `intermediate/` | `int_*_labelled`, `int_fund_transfer_pairs` | Pair both sides of a fund transfer and label every row with its `movement_kind` |
| `marts/core/` | `dim_funds`, `dim_accounts`, `dim_date`, **`fct_money_movements`** | Conformed dimensions and a ledger with one row per money event, in 29 labelled kinds |
| `marts/<page>/` | `mart_home_cash_flow_monthly`, `mart_travel_trips`, ... | Aggregates shaped for one report page |
| `semantic/` | `sem_money_parts`, `sem_travel`, `semantic_layer.yml` | Governed metrics, defined once and compiled to SQL by MetricFlow |
| `snapshots/` | `fund_settings_history` | SCD type 2 history of each fund's settings |

| Decision | Reason | Trade-off |
|---|---|---|
| One labelled ledger for all money events | Each event is classified once, and a test proves that no source row is lost | Only one Historical chart reads it so far. The other marts still use the staging and intermediate models |
| Views instead of tables | Results are always current and need no refresh job. The data is small, a few thousand rows a month | Would need incremental models at a larger volume |
| Shared logic in database functions | Triggers and dbt call the same function, so the write and read sides cannot disagree | Some logic lives outside dbt |
| Definitions stored as dbt docs blocks | Column descriptions reuse one definition of each term | A rule change touches the docs, the SQL and the tests together |

More detail is in the [dbt project README](dbt/budget_project/README.md).

## Data engineering decisions

| Decision | How it works | What it prevents |
|---|---|---|
| Forward-only migrations | Development, production and CI build from the same files. Existing rows are converted in three steps: add, backfill, enforce | Schema drift and unsafe changes to existing data |
| Integrity in the database | Foreign keys with `ON UPDATE CASCADE`, triggers for linked records, `NUMERIC` amounts, and a unique index on statement lines | Orphaned names, rounding errors and duplicate imports |
| Preview before load | The Google Sheet sync applies a change only when the sheet and the database still match the preview | Overwriting data that changed in the meantime |
| Reconciled PDF import | The reader finds columns by their position on the page, compares the rows with the printed totals, and shows them for review before loading | Silent data loss when a bank changes its layout |
| Separate environments | Each stack has its own Compose project, ports and volumes. Test data refuses to load into a database that is not marked as development | Test data in production |

## Data quality

| What is verified | Method | When |
|---|---|---|
| Keys, accepted values and relationships | dbt generic tests | CI, and monthly in production |
| Each rule gives the expected `movement_kind` | dbt unit tests | CI |
| Every source row reaches the ledger exactly once | dbt singular test | CI, and monthly in production |
| Savings add up, transfers are paired, withdrawals are linked | dbt [consistency tests](dbt/budget_project/tests/consistency) | CI, and monthly in production |
| Parsers, validation, money logic and the sync plan | pytest, no database needed | CI, on every change |
| Migrations build an empty database, and dbt rebuilds after a migration | [Shell and SQL checks](scripts/ci) | CI, when `db/` or `dbt/` changes |

In total there are 125 dbt data tests, 6 dbt unit tests and 727 Python tests.

Severity depends on the environment. In CI, a failing dbt test blocks the change. In
production, it raises a warning and stores the failing rows for review, so a data issue is
visible without blocking a release.

## AI engineering

### Design: the model selects, code calculates

Letting a language model write SQL can produce an answer that looks right and is wrong. In
this application the model never writes SQL and never states an amount:

1. Rules read the dates and names in the question.
2. A small local model (Qwen3-1.7B) chooses one metric from a closed list.
3. MetricFlow compiles the SQL for that metric, and code writes the sentence.

The model can still choose the wrong metric, but it cannot invent a number. Each answer
shows how it was worked out, so the user can notice a wrong choice.

| Capability | Approach |
|---|---|
| Explanations | An embedding model (67 MB) finds one of 58 written cards, which is shown word for word with its source. Below a similarity threshold, the chat says that it does not know |
| Follow-up questions | Each answer keeps its request as structured state. "And in 2024?" changes only the period |
| Forecasts | Two simple methods are tested on past months. The more accurate one is used, and its average error is shown |
| Portfolio and stock questions | Rules read the question and return the values of the Portfolio page |
| Unclear statement lines | A local model (Qwen2.5-1.5B) reads only the lines that the rules cannot place. Its result is kept only if the amount and words are printed on the statement |

### Evaluation

| Check | Result |
|---|---|
| Chat amounts equal to the dashboard amounts | 831 of 831 |
| Worked examples that add up to the cent | 240 of 240 |
| Correct metric chosen for a question | 37 of 39 |
| Correct explanation found for a question | 23 of 25 |
| Follow-up questions understood | 47 of 47 |

The checks use invented data, and the scored questions are not among the models' examples. The
developer wrote the questions, and the explanation cards were improved after a first score
of 16 of 25, so accuracy on real questions may be lower.

Evaluation also decides what is left out. Choosing examples separately for each question scored
lower and was slower. An embedding model ten times larger was nine times slower and no more
accurate. Neither was adopted.

## Security and privacy

- **Local by design.** The application, database and AI models run on one computer. Statements
  are processed in memory and never leave it.
- **Minimal outbound requests.** The Bank of Canada request contains only the names of public
  series and a date. Chat questions are never sent online.
- **Least privilege.** Ad hoc analysis uses a read-only database role.
- **Protected secrets.** Credentials and data are excluded from Git, and CI scans every change for
  secrets. E-mail credentials are stored in the macOS Keychain, and the monthly report is an
  AES-256 encrypted PDF.
- **Guardrails for AI agents.** [Permission rules and a hook](.claude) block coding agents from
  environment files, backups and production containers.

## Delivery and operations

- **Continuous integration.** Three GitHub Actions workflows cover linting, tests and secret
  scanning; migrations and `dbt build` on a temporary database; and the Docker image. Path
  filters run the last two only when relevant files change.
- **Deployment.** One command backs up the database, builds the image, applies migrations,
  starts the application and rebuilds the dbt models.
- **Backup and recovery.** Backups are scheduled, verified with checksums and copied to a second
  location. A restore runs in one transaction, and one command sets up a new computer from
  a backup.
- **Scheduled jobs.** Market prices and earnings data are updated on weekdays, and a savings report is
  sent every month.

## Known limitations and next steps

| Limitation | Next step |
|---|---|
| Most report marts do not read the ledger yet | Move the Home and Historical marts onto `fct_money_movements` |
| Portfolio holdings are calculated in Python | Model them in dbt |
| Views recalculate on every read | Use incremental models if the history outgrows them |
| The AI evaluation set is small and written by the developer | Add questions from real use |

## Lessons learned

- **Define the business rules first.** Written and tested definitions removed most
  disagreements between two reports.
- **Keep report logic in dbt.** Moving it out of Python made the numbers traceable and the
  application code simpler.
- **Apply team practices to a personal project.** Small changes, CI, migrations and a runbook make it
  safe to change a system that is in use every month.

## Repository layout

```text
app/          Streamlit app: pages/, modules/ (page parts), backend/ (DB access),
              models/ (Pydantic), utils/ (marts.py reads the dbt marts)
db/           migrations/ (dbmate, the only schema source), seed/dev_seed.sql (fake data)
dbt/          budget_project/: staging, intermediate, marts, semantic, snapshots, tests
etl/          Google Sheet house-cost sync (extract, transform, preview/apply load)
sql/queries/  saved read-only queries for ad hoc analysis
tests/        pytest suite (no database needed)
media/        demo video and screenshots
scripts/      backup scripts and CI checks
.github/      CI workflows
```
