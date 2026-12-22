"""MONEY_RULES.md and the dbt ledger name the same movement kinds.

MONEY_RULES.md s.2 "Ledger kinds (dbt)" is the spec; fct_money_movements'
accepted_values test, the SQL that assigns the kinds and the CI seed check
must list exactly the same kinds. Add or rename a kind in all of them in one PR.
"""
from __future__ import annotations

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
DBT = ROOT / "dbt" / "budget_project"
# Kinds that flag a data issue: the fake seed must not have them.
DATA_ISSUE_KINDS = {"unlinked_withdrawal", "move_other", "unpaired_fund_transfer"}


def kinds_in_money_rules() -> set[str]:
    text = (ROOT / "MONEY_RULES.md").read_text()
    section = text.split("### Ledger kinds (dbt)", 1)[1].split("\n## ", 1)[0]
    return set(re.findall(r"^\| `(\w+)` \|", section, re.M))


def kinds_in_schema() -> set[str]:
    data = yaml.safe_load((DBT / "models" / "marts" / "core" / "schema.yml").read_text())
    model = next(m for m in data["models"] if m["name"] == "fct_money_movements")
    column = next(c for c in model["columns"] if c["name"] == "movement_kind")
    for test in column["data_tests"]:
        if isinstance(test, dict) and "accepted_values" in test:
            return set(test["accepted_values"]["arguments"]["values"])
    raise AssertionError("movement_kind has no accepted_values test")


def kinds_in_sql() -> set[str]:
    kinds: set[str] = set()
    for name in ("int_income_labelled", "int_expense_labelled",
                 "int_transactions_labelled", "int_fund_transfer_pairs"):
        sql = re.sub(r"--.*", "", (DBT / "models" / "intermediate" / f"{name}.sql").read_text())
        kinds |= set(re.findall(r"(?:THEN|ELSE)\s+'([a-z_]+)'", sql))
        kinds |= set(re.findall(r"COALESCE\(p\.move_type,\s*'([a-z_]+)'\)", sql))
    return kinds


def test_money_rules_lists_the_ledger_kinds():
    assert len(kinds_in_money_rules()) >= 25


def test_schema_accepts_exactly_the_money_rules_kinds():
    assert kinds_in_schema() == kinds_in_money_rules()


def test_sql_assigns_exactly_the_money_rules_kinds():
    assert kinds_in_sql() == kinds_in_money_rules()


def test_seed_check_expects_every_kind_but_data_issues():
    sql = (DBT / "tests" / "assert_seed_has_every_kind.sql").read_text()
    body = sql.split("VALUES", 1)[1].split("SELECT", 1)[0]
    expected = set(re.findall(r"\('([a-z_]+)'\)", body))
    assert expected == kinds_in_money_rules() - DATA_ISSUE_KINDS
