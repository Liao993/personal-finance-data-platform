#!/bin/bash
# check_dbt_rebuild.sh — CI check for db/drop_dbt_views.sql (run after dbt build).
#
# dev.sh / prod.sh drop dbt's views before migrations (a view blocks dropping
# a column it uses) and rebuild them with dbt afterwards. This checks that:
#   1. the script drops every view in the dbt schema, and nothing in public;
#   2. it keeps tables: the fund settings history (snapshot) keeps its rows;
#   3. a migration can then drop a column the views used;
#   4. dbt run rebuilds every view.
# Fake seed only, throwaway database; uses the standard PG* variables.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
SCHEMA="${DBT_SCHEMA:-dbt_budget}"
q() { psql -tA -v ON_ERROR_STOP=1 -c "$1"; }

views_before="$(q "SELECT count(*) FROM pg_views WHERE schemaname = '$SCHEMA'")"
public_before="$(q "SELECT count(*) FROM pg_views WHERE schemaname = 'public'")"
history_before="$(q "SELECT count(*) FROM ${SCHEMA}_snapshots.fund_settings_history")"
[[ "$views_before" -gt 0 ]] || { echo "FAIL: dbt build made no views in $SCHEMA"; exit 1; }
[[ "$history_before" -gt 0 ]] || { echo "FAIL: the fund settings snapshot is empty"; exit 1; }

psql -q -v ON_ERROR_STOP=1 -f "$ROOT/db/drop_dbt_views.sql"
[[ "$(q "SELECT count(*) FROM pg_views WHERE schemaname = '$SCHEMA'")" == 0 ]] \
    || { echo "FAIL: views left in $SCHEMA"; exit 1; }
[[ "$(q "SELECT count(*) FROM pg_views WHERE schemaname = 'public'")" == "$public_before" ]] \
    || { echo "FAIL: a view in public was dropped"; exit 1; }
[[ "$(q "SELECT count(*) FROM ${SCHEMA}_snapshots.fund_settings_history")" == "$history_before" ]] \
    || { echo "FAIL: the fund settings history lost rows"; exit 1; }

# A column every staging view reads can now change (rolled back).
psql -q -v ON_ERROR_STOP=1 <<'SQL'
BEGIN;
ALTER TABLE expense ALTER COLUMN items TYPE text;
ROLLBACK;
SQL

(cd "$ROOT/dbt/budget_project" && dbt run --quiet)
[[ "$(q "SELECT count(*) FROM pg_views WHERE schemaname = '$SCHEMA'")" == "$views_before" ]] \
    || { echo "FAIL: dbt run did not rebuild every view"; exit 1; }
echo "OK: $views_before dbt views dropped and rebuilt; snapshot kept $history_before rows."
