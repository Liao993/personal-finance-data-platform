"""Static checks of the dbt project (no database needed).

The dbt layer is the reporting layer's single implementation of MONEY_RULES.md,
so these guard the things that are easy to forget: dbt is pinned, every model
is documented, every doc block a description uses exists, and the migrate step
only ever drops dbt views.
"""
from __future__ import annotations

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
DBT = ROOT / "dbt" / "budget_project"
MODELS = DBT / "models"


def _schema_entries() -> dict[str, dict]:
    entries: dict[str, dict] = {}
    for path in MODELS.rglob("*.yml"):
        data = yaml.safe_load(path.read_text()) or {}
        for model in data.get("models", []) or []:
            entries[model["name"]] = model
    return entries


def _doc_blocks() -> set[str]:
    text = "".join(p.read_text() for p in MODELS.rglob("*.md"))
    return set(re.findall(r"{%\s*docs\s+(\w+)\s*%}", text))


def test_dbt_is_pinned_in_requirements():
    reqs = (ROOT / "requirements.txt").read_text().splitlines()
    pins = {line.split("==")[0]: line.split("==")[1].strip()
            for line in reqs if line.startswith("dbt-") and "==" in line}
    assert set(pins) == {"dbt-core", "dbt-postgres", "dbt-metricflow"}, (
        "Pin dbt-core, dbt-postgres and dbt-metricflow with == in requirements.txt "
        "(CI installs exactly these).")
    assert not [l for l in reqs if l.startswith("dbt-") and "==" not in l]


def test_ci_installs_the_pinned_dbt():
    workflow = (ROOT / ".github" / "workflows" / "database.yml").read_text()
    assert "grep -E '^dbt-(core|postgres)==' requirements.txt" in workflow


def test_every_model_is_documented():
    entries = _schema_entries()
    models = sorted(p.stem for p in MODELS.rglob("*.sql"))
    missing = [m for m in models if not (entries.get(m) or {}).get("description")]
    assert not missing, f"Add these models with a description to a schema.yml: {missing}"
    stale = sorted(set(entries) - set(models))
    assert not stale, f"schema.yml lists models that do not exist: {stale}"


def test_every_doc_reference_exists():
    used = set()
    for path in list(MODELS.rglob("*.yml")) + list((DBT / "snapshots").rglob("*.yml")):
        used |= set(re.findall(r"doc\(\s*'(\w+)'\s*\)", path.read_text()))
    missing = sorted(used - _doc_blocks())
    assert not missing, f"Missing {{% docs %}} blocks in models/docs.md: {missing}"


def test_models_read_sources_and_refs_only():
    """No model names a raw table directly: lineage must go through source()/ref()."""
    raw = ("income", "expense", "transactions", "fund_categories", "accounts")
    pattern = re.compile(r"\b(?:FROM|JOIN)\s+(?:public\.)?(" + "|".join(raw) + r")\b", re.I)
    offenders = []
    for path in MODELS.rglob("*.sql"):
        sql = re.sub(r"--.*", "", path.read_text())
        ctes = {c.lower() for c in re.findall(r"(\w+)\s+AS\s+\(", sql, re.I)}
        if any(m.lower() not in ctes for m in pattern.findall(sql)):
            offenders.append(str(path.relative_to(DBT)))
    assert not offenders, f"Use source('app', ...) instead of a raw table name: {offenders}"


def test_drop_dbt_views_only_drops_views_in_dbt_schemas():
    sql = (ROOT / "db" / "drop_dbt_views.sql").read_text()
    code = re.sub(r"--.*", "", sql).upper()
    assert "DROP TABLE" not in code and "DROP SCHEMA" not in code and "TRUNCATE" not in code
    assert "LIKE 'DBT%'" in code and "<> 'PUBLIC'" in code


def test_scripts_drop_dbt_views_before_migrating():
    for script in ("dev.sh", "prod.sh"):
        text = (ROOT / script).read_text()
        assert "db/drop_dbt_views.sql" in text, script
        assert "dbt snapshot" in text, script


def test_consistency_checks_are_dbt_tests():
    folder = DBT / "tests" / "consistency"
    names = {p.stem for p in folder.glob("*.sql")}
    assert {
        "assert_month_saving_adds_up", "assert_no_negative_saved_from_deposit",
        "assert_no_unlinked_withdrawals", "assert_no_linked_mismatches",
        "assert_fund_transfers_paired", "assert_withdrawal_sign",
    } <= names
    prod = (ROOT / "prod.sh").read_text()
    assert "dbt-test)" in prod and "dbt_test" in prod


def test_a_fresh_clone_gets_its_dbt_connection_file():
    text = (ROOT / "dbt" / "profiles.yml.example").read_text()
    outputs = yaml.safe_load(text)["budget_project"]["outputs"]
    assert set(outputs) == {"dev", "prod"}
    for output in outputs.values():
        for key in ("host", "user", "password", "dbname"):
            assert "env_var(" in str(output[key]), f"{key} must come from the env file"
    for script in ("dev.sh", "prod.sh"):
        assert "profiles.yml.example" in (ROOT / script).read_text(), script
