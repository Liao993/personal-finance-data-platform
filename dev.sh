#!/bin/bash
# dev.sh — Manage the DEVELOPMENT environment (fake data only)
#
# The schema comes from db/migrations (dbmate), the same files prod uses.
#   up             start; migrate; load the fake seed if the database is empty
#   restart        recreate the dev database from scratch: migrate + seed + dbt
#   migrate        apply pending migrations, then rebuild the dbt views
#   new-migration  create db/migrations/<timestamp>_<name>.sql
#   dbt            rebuild the dbt views + fund settings history (snapshot)
#   dbt-test       run every dbt test (warnings list rows to fix)
#   get-ai-model   download the local AI models (6 GB, once)
#   get-market-data  AI Chat: download public Bank of Canada rates
#   chat-check     AI Chat: every number equals its page
#   chat-score     AI Chat: score the test questions (needs get-ai-model)
#   dbt-docs       dbt docs site with the lineage graph: http://localhost:8081

set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$(realpath "$0")")" && pwd)"

DC="docker compose \
    -p budget_dev \
    -f $SCRIPT_DIR/docker-compose.yml \
    -f $SCRIPT_DIR/docker-compose.dev.yml \
    --env-file $SCRIPT_DIR/.env.dev"

# Fresh clone: dbt's connection file is git-ignored, so make it from the template.
[[ -e "$SCRIPT_DIR/dbt/profiles.yml" ]] \
    || cp "$SCRIPT_DIR/dbt/profiles.yml.example" "$SCRIPT_DIR/dbt/profiles.yml"

CMD="${1:-up}"

wait_for_db() {
    echo "Waiting for database..."
    for _ in {1..30}; do
        if $DC exec -T db sh -lc 'pg_isready -U "$POSTGRES_USER" -d "$POSTGRES_DB"' >/dev/null 2>&1; then
            return 0
        fi
        sleep 1
    done

    echo "Database did not become ready in time."
    exit 1
}

SEED_FILE="$SCRIPT_DIR/db/seed/dev_seed.sql"

# Apply pending migrations in db/migrations (dbmate runs each file once and
# records it in the schema_migrations table). dbt's views are dropped first
# (db/drop_dbt_views.sql: views only, never a table), because Postgres refuses
# to drop or change a column a view uses; callers rebuild them with dbt.
migrate() {
    echo "Applying database migrations (dbmate)..."
    $DC exec -T db sh -lc 'psql -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f -' \
        < "$SCRIPT_DIR/db/drop_dbt_views.sql"
    # Pre-dbmate dev volume: record baseline file 01 as applied (db/adopt_legacy.sql).
    $DC exec -T db sh -lc 'psql -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f -' \
        < "$SCRIPT_DIR/db/adopt_legacy.sql"
    if ! $DC run --rm -T migrate up; then
        # The failed file was rolled back: put the views back on the old schema.
        echo "A migration FAILED (error above). Rebuilding the dbt views on the old schema..." >&2
        run_dbt || true
        exit 1
    fi
    readonly_role
}

# Read-only login for pgAdmin/DBeaver (db/readonly_role.sql). Its password is
# READONLY_DB_PASSWORD in .env.dev; empty means the login is disabled. The
# value goes to psql through the environment, so it never appears in a
# command line or in the output.
readonly_role() {
    local pw
    pw="$(sed -n 's/^[[:space:]]*READONLY_DB_PASSWORD[[:space:]]*=[[:space:]]*//p' "$SCRIPT_DIR/.env.dev" | tail -n 1)"
    pw="${pw%$'\r'}"; pw="${pw%\"}"; pw="${pw#\"}"; pw="${pw%\'}"; pw="${pw#\'}"
    READONLY_DB_PASSWORD="$pw" $DC exec -T -e READONLY_DB_PASSWORD db sh -c \
        'psql -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ro_password="$READONLY_DB_PASSWORD" -f -' \
        < "$SCRIPT_DIR/db/readonly_role.sql"
}

# The seed refuses any database not marked as development (see the guard at
# the top of db/seed/dev_seed.sql). This is the dev Compose project, so mark
# its database here; prod.sh never sets this mark.
mark_dev_database() {
    $DC exec -T db sh -lc 'psql -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "ALTER DATABASE \"$POSTGRES_DB\" SET app.environment = '"'"'development'"'"'"' </dev/null
}

load_seed() {
    mark_dev_database
    echo "Loading fake sample data..."
    $DC exec -T db sh -lc 'psql -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f -' < "$SEED_FILE"
}

# Throw away the dev database and build it again exactly like a new prod
# database: empty -> dbmate migrations -> (dev only) fake seed -> dbt.
reload_sample_data() {
    echo "Recreating the dev database (fake data only)..."
    $DC exec -T db sh -lc 'dropdb --force --if-exists -U "$POSTGRES_USER" "$POSTGRES_DB" && createdb -U "$POSTGRES_USER" "$POSTGRES_DB"'
    migrate
    load_seed

    run_dbt
}

# Build the dbt views, then record the fund settings history (snapshot).
run_dbt() {
    echo "Refreshing dbt models..."
    $DC run --rm -T dbt dbt run
    $DC run --rm -T dbt dbt snapshot
}

# New volume: the database is empty after migrating, so add the fake data.
seed_if_empty() {
    local n
    n="$($DC exec -T db sh -lc 'psql -tA -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT count(*) FROM income"')"
    if [[ "${n//[[:space:]]/}" == 0 ]]; then
        load_seed
    fi
}

new_migration() {
    local name="${1:-}"
    if [[ ! "$name" =~ ^[a-z0-9_]+$ ]]; then
        echo "Usage: ./dev.sh new-migration short_name_in_snake_case" >&2
        exit 1
    fi
    local file
    file="$SCRIPT_DIR/db/migrations/$(date -u +%Y%m%d%H%M%S)_${name}.sql"
    cat > "$file" <<'SQL'
-- migrate:up
-- Write the change here. It runs once per database, inside a transaction.
-- Convert existing rows safely: add column -> backfill -> then enforce.


-- migrate:down
-- Optional: how to undo it (used by `dbmate rollback` in dev only).

SQL
    echo "Created ${file#"$SCRIPT_DIR"/}"
    echo "Edit it, then run ./dev.sh migrate to apply it to dev."
}

case "$CMD" in
    up)
        echo "Starting DEV environment..."
        $DC up -d db
        wait_for_db
        migrate
        seed_if_empty
        $DC up -d app pgadmin
        # migrate dropped the dbt views: rebuild them now (foreground, so an
        # error shows here instead of every page saying "not built yet").
        run_dbt || echo "WARNING: dbt failed (see above). Fix, then ./dev.sh dbt" >&2
        echo ""
        echo "  budget_db_dev        → localhost:5433"
        echo "  budget_streamlit_dev → http://localhost:8502"
        ;;
    down)
        $DC down ;;
    restart)
        echo "Restarting DEV environment and reloading sample data..."
        $DC down
        $DC up -d db
        wait_for_db
        reload_sample_data
        $DC up -d app pgadmin
        echo ""
        echo "  budget_db_dev        → localhost:5433"
        echo "  budget_streamlit_dev → http://localhost:8502"
        ;;
    reload-sample)
        $DC up -d db
        wait_for_db
        reload_sample_data
        ;;
    logs)
        $DC logs -f "${2:-}" ;;
    psql)
        $DC exec db sh -lc 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"' ;;
    dbt)
        $DC up -d db
        wait_for_db
        run_dbt ;;
    get-ai-model)
        # Local AI for Upload Expense and AI Chat: downloads into ./models, once.
        # Its own path: the app's /models mount is read-only.
        $DC run --rm -T --no-deps -v "$SCRIPT_DIR/models:/model-download" \
            -e STATEMENT_AI_MODEL_DIR=/model-download/statement-reader \
            -e CHAT_AI_MODEL_DIR=/model-download/question-reader \
            -e CHAT_SEARCH_MODEL_DIR=/model-download/explanation-finder -e HF_HUB_OFFLINE=0 \
            app python -m jobs.get_ai_models </dev/null ;;
    dbt-test)
        # Every dbt test on the dev data (the fake seed must pass them all).
        $DC up -d db
        wait_for_db
        $DC run --rm -T dbt dbt test ;;
    get-market-data)
        # Public Bank of Canada rates for AI Chat; sends nothing about you.
        $DC up -d db
        wait_for_db
        $DC run --rm -T app python -m jobs.get_market_data </dev/null ;;
    chat-check)
        # Every AI Chat number against the page that shows it (read-only).
        $DC up -d db
        wait_for_db
        $DC run --rm -T app python -m jobs.check_chat_numbers </dev/null ;;
    chat-score)
        # The local model against modules/money_chat/test_questions.yml.
        $DC run --rm -T --no-deps app python -m jobs.score_chat </dev/null ;;
    dbt-docs)
        # Browse models, columns, money-rule docs and the lineage graph.
        $DC up -d db
        wait_for_db
        echo "dbt docs: http://localhost:8081  (Ctrl+C to stop)"
        $DC run --rm -p 127.0.0.1:8081:8081 dbt sh -c \
            'dbt docs generate && dbt docs serve --host 0.0.0.0 --port 8081 --no-browser' ;;
    migrate)
        $DC up -d db
        wait_for_db
        migrate
        run_dbt ;;
    run-sql)
        [[ -f "${2:-}" ]] || { echo "Usage: ./dev.sh run-sql /path/to/file.sql" >&2; exit 1; }
        $DC up -d db
        wait_for_db
        $DC exec -T db sh -lc 'psql -v ON_ERROR_STOP=1 --single-transaction -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f -' < "$2" ;;
    migrate-status)
        $DC up -d db
        wait_for_db
        $DC run --rm -T migrate status ;;
    new-migration)
        new_migration "${2:-}" ;;
    reset)
        echo "WARNING: Deletes postgres_data_dev volume. Prod unaffected."
        read -rp "Proceed? (yes/no): " C
        [[ "$C" != "yes" ]] && { echo "Aborted."; exit 0; }
        $DC down -v
        "$SCRIPT_DIR/dev.sh" up
        ;;
    *)
        echo "Usage: ./dev.sh [up|down|restart|reload-sample|logs|psql|reset]"
        echo "                [dbt|dbt-test|dbt-docs|get-ai-model|get-market-data|chat-check|chat-score]"
        echo "                [migrate|migrate-status|new-migration NAME]"
        exit 1 ;;
esac
