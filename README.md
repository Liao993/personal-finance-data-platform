# Personal Finance Data Platform

**Shows where the money goes, how much is saved, and what is set aside for each goal.**

Savings for retirement, a house and travel are often spread over several bank accounts, so no
single statement can answer these questions. I designed and built a platform that brings
everything together: the data pipeline, database, data models, dashboards and an AI chat.
I use it every month to manage my own finances. To keep those private, all data shown here
is invented.

[![Tests](https://github.com/Liao993/personal-finance-data-platform/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Liao993/personal-finance-data-platform/actions/workflows/ci.yml)
[![Database and dbt](https://github.com/Liao993/personal-finance-data-platform/actions/workflows/database.yml/badge.svg?branch=main)](https://github.com/Liao993/personal-finance-data-platform/actions/workflows/database.yml)

**Python · PostgreSQL · dbt · MetricFlow · Streamlit · Docker · GitHub Actions · local LLMs**

![Demo: a statement upload, dbt lineage and tests, the dashboards and the AI chat](media/demo.gif)

| 28 dbt models | 131 dbt tests | 727 Python tests | 831 of 831 |
|:---:|:---:|:---:|:---:|
| in 4 layers | data and unit tests | for the app's logic | AI chat numbers that match the dashboard |

## What it shows, by role

<table>
<tr>
<td width="50%" valign="top">

### Data Engineer

![A card statement read from PDF and matched with its printed total](media/ingest.png)

Loads PDFs, web forms, a Google Sheet and two online price and rate sources into
PostgreSQL. Each statement is checked against its printed total.

[PDF reader](app/modules/upload_pdf/reader) · [Sheet sync](etl) · [50 migrations](db/migrations) · [CI](.github/workflows)

</td>
<td width="50%" valign="top">

### Analytics Engineer

![dbt lineage: raw tables, staging, intermediate, ledger, report mart](media/lineage.png)

Turns raw tables into one ledger and page marts with dbt. The business rules
are written down first, then tested.

[dbt project](dbt/budget_project) · [Consistency tests](dbt/budget_project/tests/consistency)

</td>
</tr>
<tr>
<td width="50%" valign="top">

### Business Intelligence Engineer

![Dashboard: where each dollar went, and the saving rate per year](media/dashboard.png)

Answers real questions: where did the money go, and how much was saved? The
report pages read tested dbt models, and each metric has a written definition.
I built the first charts myself, then redesigned them with AI:
[my 5 prompt habits for better charts](https://ourdatajourney.substack.com/p/data-visualization-with-ai-5-prompt-26-12-28).

[Report models](dbt/budget_project/models/marts) · [Metric definitions](dbt/budget_project/models/semantic/semantic_layer.yml) · [Dashboard pages](app/pages)

</td>
<td width="50%" valign="top">

### AI Engineer

![AI chat answering a question with a governed metric](media/chat.png)

Answers questions in plain English, fully offline. A small local model picks a
defined metric and never writes SQL or amounts. Accuracy is measured.

[AI chat](app/modules/money_chat) · [Evaluation](app/jobs/score_chat.py) · [Number check](app/jobs/check_chat_numbers.py)

</td>
</tr>
</table>

## How it works

```mermaid
flowchart LR
    A[PDFs, web forms,<br/>Google Sheet, APIs] --> B[Python<br/>read and check]
    B --> C[(PostgreSQL)]
    C --> D[dbt<br/>clean, label, test]
    D --> E[Dashboards]
    D --> F[Metrics] --> G[AI chat<br/>offline]
```

## How I work with AI agents

I built this app first, and later brought in AI agents to improve it. I set the
rules and decide what gets built, the agent writes code and tests, and I check the
result on my own data and release it. [Guardrails](.claude/hooks) keep
agents away from my real data, and [my workflow](.claude/skills) is written down:
plan, approve, build, review.

## Want more?

- **[Introduction to the whole application](media/demo.mp4?raw=true)** (video, MP4): a PDF is
  read and checked, dbt builds and tests the models, the dashboard shows where the money went,
  and the AI chat answers a question about it
- **[Engineering details](ENGINEERING.md)**: architecture, design decisions and trade-offs, data quality and AI evaluation
- **[Runbook](RUNBOOK.md)**: run it with invented data, deploy, back up and restore
