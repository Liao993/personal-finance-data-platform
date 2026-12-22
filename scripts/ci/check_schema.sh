#!/bin/bash
# check_schema.sh — CI check for the dbmate migrations in db/migrations.
#
# Uses only the fake seed in db/seed/dev_seed.sql. Never point it at prod.
# Connection comes from the standard PG* environment variables; dbmate runs in
# the same Docker image (and through the same db/dbmate.sh) as dev and prod.
#
# 0. Guard: the seed refuses a database not marked as development.
# 1. Fresh build: an empty database is migrated, then seeded.
# 2. Data rule: only income with exclude_from_monthly = TRUE has a linked
#    transaction, and there are no unlinked "income deposit" rows.
# 3. Restart: running `dbmate up` again applies nothing and changes no data.
# 4. Adoption: a database built the old way (like prod before dbmate, with
#    duplicate expense rows and no dedupe index): the dedupe migration stops
#    without changing data; once the duplicate is fixed, adopt_legacy.sql +
#    `dbmate up` change no data and end with the same schema as a fresh build.
#    Old prod only ever had the migrations written before it switched to
#    dbmate (LAST_PRE_DBMATE_ERA); the later ones run afterwards as normal
#    migrations (they may change data, e.g. drop a column).
set -euo pipefail
export PGOPTIONS="${PGOPTIONS:---client-min-messages=warning}"

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
MIGRATIONS=("$ROOT"/db/migrations/*.sql)
SEED="$ROOT/db/seed/dev_seed.sql"
FRESH_DB="$PGDATABASE"
LEGACY_DB="${PGDATABASE}_legacy"
# Last migration version of the time prod still ran files by hand (Dec 5, 2026).
LAST_PRE_DBMATE_ERA=20261205999999
PRE_ERA_DIR="$(mktemp -d)"
trap 'rm -rf "$PRE_ERA_DIR"' EXIT
PRE_ERA=()
for f in "${MIGRATIONS[@]}"; do
    v="$(basename "$f")"; v="${v%%_*}"
    if [[ ! "$v" > "$LAST_PRE_DBMATE_ERA" ]]; then
        PRE_ERA+=("$f")
        cp "$f" "$PRE_ERA_DIR/"
    fi
done
chmod -R a+rX "$PRE_ERA_DIR"
DBMATE_IMAGE="$(grep -oE 'ghcr\.io/amacneil/dbmate:[0-9.]+' "$ROOT/docker-compose.yml")"

dbmate_on() { # dbmate_on <database> <dbmate args...>; MIGRATIONS_FROM=pre-era for old files only
    local db="$1"; shift
    local dir=/db/migrations extra=()
    if [[ "${MIGRATIONS_FROM:-}" == pre-era ]]; then
        dir=/pre-era
        extra=(-v "$PRE_ERA_DIR:/pre-era:ro")
    fi
    docker run --rm --network host \
        -v "$ROOT/db:/db:ro" "${extra[@]}" \
        -e POSTGRES_USER="$PGUSER" -e POSTGRES_PASSWORD="$PGPASSWORD" \
        -e POSTGRES_HOST="$PGHOST" -e POSTGRES_PORT="$PGPORT" -e POSTGRES_DB="$db" \
        -e DBMATE_MIGRATIONS_DIR="$dir" -e DBMATE_NO_DUMP_SCHEMA=true \
        --entrypoint /bin/sh "$DBMATE_IMAGE" /db/dbmate.sh "$@"
}

run_sql() { # run_sql <database> <file>
    psql -d "$1" -q -v ON_ERROR_STOP=1 -f "$2" >/dev/null
}

run_up() { # run_up <database> <migration>: only its -- migrate:up part
    sed '/^-- migrate:down/,$d' "$2" | psql -d "$1" -q -v ON_ERROR_STOP=1 >/dev/null
}

# One line per public table: name, row count and a hash of all its rows.
snapshot() {
    local db="$1" t
    for t in $(psql -d "$db" -tA -c "SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename <> 'schema_migrations' ORDER BY 1"); do
        psql -d "$db" -tA -c "SELECT '$t', count(*), md5(coalesce(string_agg(x::text, '|' ORDER BY x::text), '')) FROM public.\"$t\" x"
    done
}

expect_up_to_date() {
    if ! dbmate_on "$1" status --exit-code >/dev/null; then
        dbmate_on "$1" status || true
        echo "FAIL: $1 still has pending migrations."
        exit 1
    fi
}

same_or_fail() { # same_or_fail <label> <before> <after>
    if [[ "$2" != "$3" ]]; then
        echo "FAIL: $1 changed data."
        diff <(echo "$2") <(echo "$3") || true
        exit 1
    fi
}

# The seed only runs on a database marked as development (like dev.sh does).
mark_dev() {
    psql -q -c "ALTER DATABASE \"$1\" SET app.environment = 'development'"
}

echo "== 0. The seed refuses a database that is not marked as development"
GUARD_DB="${PGDATABASE}_guard"
psql -q -c "DROP DATABASE IF EXISTS \"$GUARD_DB\"" -c "CREATE DATABASE \"$GUARD_DB\""
run_sql "$GUARD_DB" "$ROOT/db/adopt_legacy.sql"
dbmate_on "$GUARD_DB" up
psql -d "$GUARD_DB" -q -v ON_ERROR_STOP=1 \
    -c "INSERT INTO income_sources (name) VALUES ('guard check')" \
    -c "INSERT INTO income (date, amount, source) VALUES ('2030-01-01', 1.00, 'guard check')"
before="$(snapshot "$GUARD_DB")"
if psql -d "$GUARD_DB" -q -v ON_ERROR_STOP=1 -f "$SEED" >/dev/null 2>&1; then
    echo "FAIL: dev_seed.sql ran on a database not marked as development."
    exit 1
fi
same_or_fail "dev_seed.sql on an unmarked database" "$before" "$(snapshot "$GUARD_DB")"
# A tool that keeps going after errors: the transaction still blocks TRUNCATE.
sed '/^\\set ON_ERROR_STOP/d' "$SEED" | psql -d "$GUARD_DB" -q -v ON_ERROR_STOP=0 >/dev/null 2>&1 || true
same_or_fail "dev_seed.sql on an unmarked database, errors ignored" "$before" "$(snapshot "$GUARD_DB")"
psql -q -c "DROP DATABASE \"$GUARD_DB\""
echo "  OK"

echo "== 1. Fresh build: dbmate up on an empty database, then the fake seed"
mark_dev "$FRESH_DB"
# dev.sh and prod.sh run adopt_legacy.sql before every dbmate up, also on a
# brand-new empty database (./dev.sh restart, a new computer).
run_sql "$FRESH_DB" "$ROOT/db/adopt_legacy.sql"
dbmate_on "$FRESH_DB" up
run_sql "$FRESH_DB" "$SEED"
expect_up_to_date "$FRESH_DB"

echo "== 2. Income rule"
bad="$(psql -d "$FRESH_DB" -tA -c "
    SELECT (SELECT count(*) FROM transactions t JOIN income i ON i.id = t.income_id
            WHERE NOT i.exclude_from_monthly)
         + (SELECT count(*) FROM transactions
            WHERE income_id IS NULL AND source_notes LIKE 'income deposit%')
         + (SELECT count(*) FROM transactions
            WHERE income_id IS NULL AND transaction_type = 'Deposit' AND fund_category = 'Others')")"
if [[ "$bad" != 0 ]]; then
    echo "FAIL: $bad transaction(s) break the rule: income is not copied into transactions (no unlinked \"Others\" deposits); only income with exclude_from_monthly = TRUE has a linked deposit."
    exit 1
fi
echo "  OK"

echo "== 2b. Fund-paid expenses use the default spending account"
psql -d "$FRESH_DB" -q -v ON_ERROR_STOP=1 <<'SQL' >/dev/null
BEGIN;
UPDATE accounts SET is_default_spending = FALSE;
UPDATE accounts SET is_default_spending = TRUE WHERE name = 'Home Reserve';
INSERT INTO expense (date, items, amount, category, source_notes, payment_method,
                     exclude_from_monthly, target_fund_category)
VALUES ('2030-01-01', 'ci trigger check', 12.00, 'Grocery', 'ci', 'Cash',
        TRUE, 'Emergency Funds');
DO $$
BEGIN
    IF (SELECT account_name FROM transactions WHERE source_notes = 'ci') IS DISTINCT FROM 'Home Reserve' THEN
        RAISE EXCEPTION 'withdrawal was not created under the default spending account';
    END IF;
END $$;
ROLLBACK;
SQL
echo "  OK"

echo "== 2c. Expense and income changes adjust the month's travel saving"
run_sql "$FRESH_DB" "$ROOT/scripts/ci/check_travel_saving.sql"
echo "  OK"

echo "== 2d. Linked transactions follow their expense or income (no orphans)"
run_sql "$FRESH_DB" "$ROOT/scripts/ci/check_linked_transactions.sql"
echo "  OK"

echo "== 2e. Read-only role: reads every table, cannot change data (db/readonly_role.sql)"
before="$(snapshot "$FRESH_DB")"
psql -d "$FRESH_DB" -q -v ON_ERROR_STOP=1 -v ro_password=ci-readonly -f "$ROOT/db/readonly_role.sql" >/dev/null
psql -d "$FRESH_DB" -q -v ON_ERROR_STOP=1 -v ro_password=ci-readonly -f "$ROOT/db/readonly_role.sql" >/dev/null
same_or_fail "db/readonly_role.sql" "$before" "$(snapshot "$FRESH_DB")"
psql -d "$FRESH_DB" -q -v ON_ERROR_STOP=1 <<'SQL' >/dev/null
CREATE TABLE ci_later_table (id int);   -- made after the script: default privileges
SET ROLE budget_readonly;
DO $$
DECLARE t text;
BEGIN
    FOR t IN SELECT format('%I.%I', schemaname, tablename) FROM pg_tables
             WHERE schemaname NOT IN ('pg_catalog', 'information_schema')
    LOOP
        EXECUTE 'SELECT count(*) FROM ' || t;
    END LOOP;
    BEGIN
        DELETE FROM expense;
        RAISE EXCEPTION 'budget_readonly could delete rows';
    EXCEPTION WHEN insufficient_privilege THEN NULL;
    END;
    BEGIN
        CREATE TABLE public.ci_readonly_probe (id int);
        RAISE EXCEPTION 'budget_readonly could create a table';
    EXCEPTION WHEN insufficient_privilege THEN NULL;
    END;
END $$;
RESET ROLE;
DROP TABLE ci_later_table;
SQL
echo "  OK"

echo "== 3. Restart: a second dbmate up must change nothing"
before="$(snapshot "$FRESH_DB")"
dbmate_on "$FRESH_DB" up
same_or_fail "re-running dbmate up" "$before" "$(snapshot "$FRESH_DB")"
echo "  OK"

echo "== 4. Adoption of a database built the old way (like prod before dbmate)"
# Old prod: Postgres ran file 01 once at creation (an older 01, without the
# expense dedupe index), then every './prod.sh up' re-ran files 03 and later.
# Real data can hold duplicate expense rows, so 05 skipped that index.
# No schema_migrations table yet (adopt_legacy.sql creates it). Step 5 checks
# an empty one, as a first failed dbmate attempt leaves behind.
psql -q -c "DROP DATABASE IF EXISTS \"$LEGACY_DB\"" -c "CREATE DATABASE \"$LEGACY_DB\""
mark_dev "$LEGACY_DB"
for f in "${PRE_ERA[@]}"; do
    run_up "$LEGACY_DB" "$f"
done
run_sql "$LEGACY_DB" "$SEED"
psql -d "$LEGACY_DB" -q -v ON_ERROR_STOP=1 <<'SQL'
DROP INDEX unique_expense_ingestion_entry;
INSERT INTO expense (date, items, amount, category, source_notes, payment_method)
SELECT date, items, amount, category, source_notes, payment_method FROM expense ORDER BY id LIMIT 1;
SQL
# Old prod re-ran the baseline files (2026120400000N_*) on every start.
for f in "$ROOT"/db/migrations/2026120400000*.sql; do
    [[ "$f" == "${MIGRATIONS[0]}" ]] || run_up "$LEGACY_DB" "$f"
done
before="$(snapshot "$LEGACY_DB")"
run_sql "$LEGACY_DB" "$ROOT/db/adopt_legacy.sql"
# The duplicate blocks the dedupe migration: it must stop with an error and
# change no data.
if MIGRATIONS_FROM=pre-era dbmate_on "$LEGACY_DB" up >/tmp/dedupe.log 2>&1; then
    echo "FAIL: migrations ran although duplicate expense rows exist."
    exit 1
fi
grep -q "Cannot turn on expense duplicate protection" /tmp/dedupe.log \
    || { cat /tmp/dedupe.log; echo "FAIL: expected the duplicate-protection error."; exit 1; }
same_or_fail "a failed dedupe migration" "$before" "$(snapshot "$LEGACY_DB")"
# Owner fixes the duplicate (one-off, as on prod), then migrates again.
psql -d "$LEGACY_DB" -q -v ON_ERROR_STOP=1 -c "DELETE FROM expense WHERE id = (SELECT max(id) FROM expense)"
before="$(snapshot "$LEGACY_DB")"
MIGRATIONS_FROM=pre-era dbmate_on "$LEGACY_DB" up
MIGRATIONS_FROM=pre-era expect_up_to_date "$LEGACY_DB"
same_or_fail "adopting an existing database" "$before" "$(snapshot "$LEGACY_DB")"
# Then the migrations written since run as usual.
dbmate_on "$LEGACY_DB" up
expect_up_to_date "$LEGACY_DB"

# Schema fingerprint from the catalog (columns, constraints, indexes,
# triggers, functions, views), independent of the pg_dump version.
schema() {
    psql -d "$1" -tA <<'SQL'
SELECT 'col', table_name, column_name, data_type, coalesce(column_default, ''), is_nullable
  FROM information_schema.columns WHERE table_schema = 'public' ORDER BY 2, 3;
SELECT 'con', conrelid::regclass::text, conname, pg_get_constraintdef(oid)
  FROM pg_constraint WHERE connamespace = 'public'::regnamespace ORDER BY 2, 3;
SELECT 'idx', indexdef FROM pg_indexes WHERE schemaname = 'public' ORDER BY 2;
SELECT 'trg', tgrelid::regclass::text, tgname, pg_get_triggerdef(oid)
  FROM pg_trigger WHERE NOT tgisinternal ORDER BY 2, 3;
SELECT 'fn', proname, md5(prosrc) FROM pg_proc
  WHERE pronamespace = 'public'::regnamespace ORDER BY 2, 3;
SELECT 'view', viewname, md5(definition) FROM pg_views WHERE schemaname = 'public' ORDER BY 2;
SQL
}
if ! diff <(schema "$FRESH_DB") <(schema "$LEGACY_DB") >/tmp/schema.diff; then
    echo "FAIL: adopted schema differs from a fresh build:"
    cat /tmp/schema.diff
    exit 1
fi
psql -q -c "DROP DATABASE \"$LEGACY_DB\""
echo "  OK: adoption changed no data and matches a fresh build"

echo "== 5. adopt_legacy.sql with an empty schema_migrations table"
psql -q -c "DROP DATABASE IF EXISTS \"$LEGACY_DB\"" -c "CREATE DATABASE \"$LEGACY_DB\""
psql -d "$LEGACY_DB" -q -v ON_ERROR_STOP=1 \
    -c "CREATE TABLE expense (id int)" \
    -c "CREATE TABLE schema_migrations (version varchar(128) PRIMARY KEY)"
run_sql "$LEGACY_DB" "$ROOT/db/adopt_legacy.sql"
if [[ "$(psql -d "$LEGACY_DB" -tA -c "SELECT string_agg(version, ',') FROM schema_migrations")" != 20261204000001 ]]; then
    echo "FAIL: baseline 01 was not recorded"
    exit 1
fi
psql -q -c "DROP DATABASE \"$LEGACY_DB\""
echo "  OK"
echo "All schema checks passed."
