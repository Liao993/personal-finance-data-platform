---
name: pre-pr-check
description: Run every local quality gate before opening a pull request in this repo.
disable-model-invocation: true
---
Run in order and stop at the first failure:
1. `ruff check --select E9,F63,F7,F82 .`
2. `pytest -q`
3. If `db/` or `dbt/` changed: `./dev.sh restart`, then `./dev.sh dbt-test`.
4. `git diff origin/main --stat` and skim the diff: no `.env` files, dumps,
   real account names, amounts, personal paths or prod row ids.
5. If a report or money rule changed: MONEY_RULES.md, models/docs.md and the
   dbt tests changed in the same branch.

Report a table: gate | result | notes. Then draft the PR description, ending
with "Your steps" (exact commands for the owner, e.g. dump + deploy).
