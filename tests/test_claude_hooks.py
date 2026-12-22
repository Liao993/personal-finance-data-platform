"""The Claude Code guard hook blocks prod and secrets, and lets dev work through."""
import importlib.util
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[1] / ".claude" / "hooks" / "guard_prod.py"
spec = importlib.util.spec_from_file_location("guard_prod", HOOK)
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)


@pytest.mark.parametrize("command", [
    "./prod.sh up",
    "bash -c 'cd scripts && ../prod.sh deploy'",
    "docker compose -p budget_prod ps",
    "cat .env",
    "cat .env.prod",
    "head .env.dev",
    "ls backups/",
    "cat service/key.json",
    "cat dbt/profiles.yml",
    "cat .streamlit/secrets.toml",
    "pg_dump budget_db",
    "docker exec budget_db psql",
    "docker logs budget_streamlit",
])
def test_blocks_prod_and_secrets(command):
    assert guard.reason(command) is not None


@pytest.mark.parametrize("command", [
    "./dev.sh up",
    "./dev.sh dbt-test",
    "cp .env.example /tmp/env",
    "docker exec budget_db_dev psql -d budget_db",
    "psql -h localhost -p 5433 -d budget_db",
    "pytest -q",
    "ruff check --select E9,F63,F7,F82 .",
    "git status",
])
def test_allows_dev_work(command):
    assert guard.reason(command) is None
