#!/bin/bash
# prod.sh — Manage the PRODUCTION environment
#
# Everything runs inside main(), called on the last line: bash then reads the
# whole file before running anything, so `deploy` can update this very file
# (git merge) while it runs.

set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$(realpath "$0")")" && pwd)"
DC_PROJECT=budget_prod
ENV_FILE="$SCRIPT_DIR/.env.prod"
DC=(docker compose
    -p "$DC_PROJECT"
    -f "$SCRIPT_DIR/docker-compose.yml"
    -f "$SCRIPT_DIR/docker-compose.prod.yml"
    --env-file "$ENV_FILE")

# Backups live OUTSIDE the project folder: BACKUP_DIR=/path in .env.prod
# (default ~/personal_finance_backups). See scripts/db_backup.sh.
# shellcheck source=scripts/db_backup.sh
source "$SCRIPT_DIR/scripts/db_backup.sh"
# shellcheck source=scripts/backup_schedule.sh
source "$SCRIPT_DIR/scripts/backup_schedule.sh"
# shellcheck source=scripts/price_report.sh
source "$SCRIPT_DIR/scripts/price_report.sh"
# shellcheck source=scripts/savings_email.sh
source "$SCRIPT_DIR/scripts/savings_email.sh"

wait_for_db() {
    echo "Waiting for database..."
    for _ in {1..30}; do
        if "${DC[@]}" exec -T db sh -lc 'pg_isready -U "$POSTGRES_USER" -d "$POSTGRES_DB"' </dev/null >/dev/null 2>&1; then
            return 0
        fi
        sleep 1
    done

    echo "Database did not become ready in time."
    exit 1
}

# Pre-dbmate database: record the baseline file 01 as applied (see db/adopt_legacy.sql).
adopt_legacy_db() {
    "${DC[@]}" exec -T db sh -lc 'psql -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f -' \
        < "$SCRIPT_DIR/db/adopt_legacy.sql"
}

# Apply pending database migrations from db/migrations with dbmate.
# dbmate records every applied file in the schema_migrations table, so a file
# runs once per database; a restart with nothing new changes nothing.
#   migrate_db backup     back up first if anything is pending (up, restart)
#   migrate_db no-backup  caller already backed up (deploy, restore)
migrate_db() {
    local mode="${1:-backup}" rc=0
    "${DC[@]}" run --rm -T migrate status --exit-code </dev/null >/dev/null 2>&1 || rc=$?
    case "$rc" in
        0) echo "Database schema is up to date (no pending migrations)."
           readonly_role
           return 0 ;;
        1) ;;
        *) echo "Could not read the migration status:" >&2
           "${DC[@]}" run --rm -T migrate status </dev/null >&2 || true
           exit 1 ;;
    esac

    echo "Pending migrations:"
    "${DC[@]}" run --rm -T migrate status </dev/null | grep -F '[ ]' || true
    # Pre-dbmate database: app tables exist but schema_migrations is missing or
    # empty. Checked in two steps: a query that names a missing table fails
    # (a brand-new empty database has neither table).
    local legacy=f
    if [[ "$(_bk_sql_value "SELECT to_regclass('public.expense') IS NOT NULL")" == t ]]; then
        legacy=t
        if [[ "$(_bk_sql_value "SELECT to_regclass('public.schema_migrations') IS NOT NULL")" == t ]]; then
            legacy="$(_bk_sql_value "SELECT NOT EXISTS (SELECT 1 FROM public.schema_migrations)")"
        fi
    fi
    if [[ "${legacy//[[:space:]]/}" == t ]]; then
        echo
        echo "First run with dbmate on this database. Your tables already exist:"
        echo "file 01 (initial tables) is recorded as already applied, and files 03"
        echo "and later run once more (exactly what every old './prod.sh up' did),"
        echo "then are recorded. From now on a file runs only once."
    fi
    if [[ "$mode" == backup && "$(_bk_sql_value "SELECT to_regclass('public.expense') IS NOT NULL")" != t ]]; then
        echo "New empty database: nothing to back up yet."
    elif [[ "$mode" == backup ]]; then
        echo
        echo "Backing up before applying migrations..."
        backup_create pre-migrate
    fi
    adopt_legacy_db
    # dbt's views would block a migration that drops or changes a column they
    # use: drop them first (views only, never a table, so the fund settings
    # history stays). Every caller runs dbt afterwards to rebuild them.
    drop_dbt_views
    # </dev/null: never swallow keyboard input meant for a later prompt.
    if ! "${DC[@]}" run --rm -T migrate up </dev/null; then
        # dbmate rolls the failed file back, so the tables are as before:
        # rebuild the report views on them, or every page says "not built".
        echo "" >&2
        echo "A migration FAILED (error above). Your data is unchanged; the failed" >&2
        echo "file was rolled back. Rebuilding the report views on the old schema..." >&2
        run_dbt || echo "dbt could not rebuild the views (see above)." >&2
        echo "Send the error above to Claude; do not run deploy again until fixed." >&2
        exit 1
    fi
    readonly_role
}

# db/drop_dbt_views.sql: drops the views in the dbt schemas (names starting
# with "dbt", never public). Changes no data.
drop_dbt_views() {
    "${DC[@]}" exec -T db sh -lc 'psql -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f -' \
        < "$SCRIPT_DIR/db/drop_dbt_views.sql"
}

# Rebuild the dbt views, then record the fund settings history (a dbt
# snapshot: one dated row each time a fund's type, % or order changed).
# -T: no TTY. With stdin from /dev/null (or no terminal) `docker compose run`
# would otherwise stop with "the input device is not a TTY" before dbt runs.
run_dbt() {
    "${DC[@]}" run --rm -T dbt dbt run </dev/null
    "${DC[@]}" run --rm -T dbt dbt snapshot </dev/null
}

# For up/restart: rebuild the views in the foreground (a migration may have
# just dropped them) but never stop the app from starting if dbt fails.
refresh_dbt() {
    echo "Refreshing the report views (dbt)..."
    run_dbt || echo "WARNING: dbt failed (see above); report pages will say the views are not built. Fix, then ./prod.sh dbt" >&2
}

# Every dbt test: the consistency checks (dbt/budget_project/tests) and the
# model tests. On your data a failed check is a WARN (rows kept in the
# <schema>_dbt_test__audit tables for pgAdmin); never stops a deploy.
dbt_test() {
    if "${DC[@]}" run --rm -T dbt dbt test </dev/null; then
        echo ""
        echo "dbt tests done. A WARN line = a check with rows to fix by hand:"
        echo "open its table in pgAdmin (schema <DBT_SCHEMA>_dbt_test__audit) as budget_readonly."
    else
        echo "dbt test could not finish (see above). Your data is unchanged." >&2
    fi
}

# Read-only login for pgAdmin/DBeaver (db/readonly_role.sql), applied after
# every migrate, so also after a restore (backups are restored without
# grants). Password: READONLY_DB_PASSWORD in .env.prod; empty disables the
# login. The value reaches psql through the environment, never a command line.
readonly_role() {
    READONLY_DB_PASSWORD="$(_bk_env_value READONLY_DB_PASSWORD)" \
        "${DC[@]}" exec -T -e READONLY_DB_PASSWORD db sh -c \
        'psql -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ro_password="$READONLY_DB_PASSWORD" -f -' \
        < "$SCRIPT_DIR/db/readonly_role.sql"
}

# New computer, in one command: ./prod.sh setup <backup folder or .dump file>
# .env.prod check -> build -> start db -> refuse if prod already has data ->
# migrate -> restore the backup -> migrate (newer files) -> start app -> dbt ->
# first backup on this computer (so `latest` exists).
setup_new_computer() {
    local src="${1:-}"
    if [[ -z "$src" ]]; then
        echo "Usage: ./prod.sh setup /path/to/backup_folder   (or a .dump file)" >&2
        echo "Copy your newest backup folder (e.g. 2026-12-04_210000) to this computer first." >&2
        exit 1
    fi

    echo "== 1/7 Checking Docker"
    if ! docker info >/dev/null 2>&1; then
        echo "Docker is not running. Open Docker Desktop, wait for \"Engine running\", then run this again." >&2
        exit 1
    fi

    echo "== 2/7 Checking .env.prod"
    if [[ ! -f "$ENV_FILE" ]]; then
        cp "$SCRIPT_DIR/.env.example" "$ENV_FILE"
        chmod 600 "$ENV_FILE"
        echo "Created .env.prod from .env.example. If you saved your old .env.prod, paste it"
        echo "over this file. Otherwise open it and set at least:"
        echo "  POSTGRES_PASSWORD   a new strong password (from your password manager)"
        echo "  BACKUP_DIR          a folder OUTSIDE this project, e.g. ~/personal_finance_backups"
        echo "  PGADMIN_DEFAULT_PASSWORD, and BACKUP_COPY_DIR if you keep a second copy"
        echo "Then run the same command again."
        exit 1
    fi
    local pw
    pw="$(_bk_env_value POSTGRES_PASSWORD)"
    if [[ -z "$pw" || "$pw" == change-me ]]; then
        echo "POSTGRES_PASSWORD in .env.prod is still empty or 'change-me'. Set a real one, then run again." >&2
        exit 1
    fi
    backup_resolve_dir
    echo "  Backups will be stored in $BACKUP_DIR"

    echo "== 3/7 Checking the backup"
    if [[ -d "$src" ]]; then
        [[ -f "$src/manifest.txt" || -f "$src/full.dump" ]] \
            || { echo "$src has no full.dump or manifest.txt: is it a backup folder?" >&2; exit 1; }
    elif [[ ! -f "$src" || "$src" != *.dump ]] && [[ ! -d "$BACKUP_DIR/$src" ]]; then
        echo "Backup not found: $src" >&2
        exit 1
    fi
    echo "  Found $src"

    echo "== 4/7 Building and starting the database"
    "${DC[@]}" build app dbt
    "${DC[@]}" up -d db
    wait_for_db
    local rows=0
    if [[ "$(_bk_sql_value "SELECT to_regclass('public.expense') IS NOT NULL")" == t ]]; then
        rows="$(_bk_sql_value "SELECT (SELECT count(*) FROM public.expense) + (SELECT count(*) FROM public.income)")"
    fi
    if [[ "$rows" != 0 ]]; then
        echo "This computer already has prod data ($rows income/expense rows). setup is only" >&2
        echo "for an empty prod database. To replace the data, use ./prod.sh restore instead." >&2
        exit 1
    fi
    migrate_db no-backup

    echo "== 5/7 Restoring your data"
    backup_restore "$src"
    migrate_db no-backup

    echo "== 6/7 Starting the app and refreshing dbt"
    "${DC[@]}" up -d app pgadmin
    "${DC[@]}" run --rm -T dbt dbt run --full-refresh

    echo "== 7/7 First backup on this computer"
    backup_create manual

    echo ""
    echo "Setup complete. Open http://localhost:8501 (this computer only)."
    echo "Not in a backup, so still to do: the AI models, the Google Sheet key and the"
    echo "automatic jobs. See \"Setting up on a new computer\" in RUNBOOK.md."
}

usage() {
    cat <<'USAGE'
Usage: ./prod.sh <command>
  setup BACKUP              new computer: check .env.prod, build, start,
                           restore BACKUP (folder or .dump), dbt, first backup
  up | down | restart | build | logs [svc] | psql
  dbt                      rebuild the dbt views + fund settings history
  get-ai-model             download the local AI models (6 GB, once)
  get-market-data          AI Chat: download public Bank of Canada rates (also
                           part of the daily price job)
  chat-check               AI Chat: every number equals its page (read-only;
                           prints no amounts, only what differs)
  dbt-test                 monthly check: every dbt test (consistency checks
                           warn with the rows to fix; changes no data)
  migrate                  apply pending migrations (backs up first if any),
                           then rebuild the dbt views
  migrate-status           list applied and pending migrations
  run-sql FILE             back up, then run a SQL file in one transaction
                           (one-off data loads and fixes; keep FILE outside
                           the repository)
  dump                     back up the database (full.dump + one file per table)
  backups                  list backup sets
  backup-copy              copy the latest backup to BACKUP_COPY_DIR (second copy)
  schedule daily|weekly [HH:MM] | status | test | off
                           automatic backups on this Mac (default 21:00)
  schedule-prices daily [HH:MM] | status | test | off
                           fetch prices + EPS Mon-Fri (default 18:00) and
                           e-mail the "what to buy" report on signal days
  report-email setup | test | status | off
                           Gmail address + app password in macOS Keychain
                           (never in a file) for the daily report
  savings-email setup | send | schedule [DAY] [HH:MM] | unschedule | status | off
                           monthly savings report as a password-protected PDF
                           (password in macOS Keychain; default day 1, 09:00)
  deploy                   backup -> pull main -> build -> migrate -> start ->
                           dbt run + snapshot -> dbt test (warnings only)
  restore [SET] [--tables "t1 t2"] [--no-dbt]
                           SET = latest (default), a timestamp folder name, a
                           folder path, or a .dump file. Without --tables the
                           whole database is replaced.
USAGE
}

main() {
    local CMD="${1:-up}"
    # Passwords and the Google key: only this Mac user may read them.
    chmod go-rwx "$ENV_FILE" 2>/dev/null || true
    chmod -R go-rwx "$SCRIPT_DIR/service" 2>/dev/null || true
    # Fresh clone: dbt's connection file is git-ignored, so make it from the template.
    [[ -e "$SCRIPT_DIR/dbt/profiles.yml" ]] \
        || cp "$SCRIPT_DIR/dbt/profiles.yml.example" "$SCRIPT_DIR/dbt/profiles.yml"
    case "$CMD" in
        setup)
            setup_new_computer "${2:-}" ;;
        up)
            echo "Starting PROD environment..."
            "${DC[@]}" build app dbt
            "${DC[@]}" up -d db
            wait_for_db
            migrate_db backup
            "${DC[@]}" up -d app pgadmin
            refresh_dbt
            echo ""
            echo "  budget_db        → internal only"
            echo "  budget_streamlit → http://localhost:8501 (this computer only)"
            ;;
        down)
            "${DC[@]}" down ;;
        restart)
            echo "Restarting PROD environment and applying schema migrations..."
            "${DC[@]}" build app dbt
            "${DC[@]}" down
            "${DC[@]}" up -d db
            wait_for_db
            migrate_db backup
            "${DC[@]}" up -d app pgadmin
            refresh_dbt ;;
        build)
            "${DC[@]}" build app dbt ;;
        logs)
            "${DC[@]}" logs -f ${2:+"$2"} ;;
        psql)
            "${DC[@]}" exec db sh -lc 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"' ;;
        migrate|schema)
            # "schema" is the old name; kept so older scripts still work.
            "${DC[@]}" up -d db
            wait_for_db
            migrate_db "${2:-backup}"
            # restore/deploy rebuild dbt themselves, after starting the app.
            [[ "${2:-}" == no-backup ]] || run_dbt ;;
        migrate-status)
            "${DC[@]}" up -d db
            wait_for_db
            "${DC[@]}" run --rm -T migrate status ;;
        run-sql)
            local sql_file="${2:-}"
            if [[ -z "$sql_file" || ! -f "$sql_file" ]]; then
                echo "Usage: ./prod.sh run-sql /path/to/file.sql" >&2
                exit 1
            fi
            "${DC[@]}" up -d db
            wait_for_db
            backup_create pre-run-sql
            "${DC[@]}" exec -T db sh -lc \
                'psql -v ON_ERROR_STOP=1 --single-transaction -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f -' \
                < "$sql_file" ;;
        dbt)
            run_dbt ;;
        get-ai-model)
            # Local AI for Upload Expense and AI Chat: downloads into ./models, once.
            # Its own path: the app's /models mount is read-only.
            "${DC[@]}" run --rm -T --no-deps -v "$SCRIPT_DIR/models:/model-download" \
                -e STATEMENT_AI_MODEL_DIR=/model-download/statement-reader \
                -e CHAT_AI_MODEL_DIR=/model-download/question-reader \
            -e CHAT_SEARCH_MODEL_DIR=/model-download/explanation-finder -e HF_HUB_OFFLINE=0 \
                app python -m jobs.get_ai_models </dev/null ;;
        get-market-data)
            # Public Bank of Canada rates for AI Chat; sends nothing about you.
            "${DC[@]}" up -d db
            wait_for_db
            "${DC[@]}" run --rm -T app python -m jobs.get_market_data </dev/null ;;
        chat-check)
            # Every AI Chat number against the page that shows it (read-only).
            "${DC[@]}" up -d db
            wait_for_db
            "${DC[@]}" run --rm -T app python -m jobs.check_chat_numbers </dev/null ;;
        dbt-test)
            # Monthly check (replaces pasting consistency_check.sql): record
            # the fund settings history, then run every dbt test. A WARN line
            # names a check with rows to fix by hand; it never changes data.
            "${DC[@]}" up -d db
            wait_for_db
            "${DC[@]}" run --rm -T dbt dbt snapshot </dev/null
            dbt_test ;;
        dump|backup)
            "${DC[@]}" up -d db
            wait_for_db
            backup_create manual ;;
        backups)
            backup_list ;;
        backup-copy)
            # Copy the latest backup to BACKUP_COPY_DIR (e.g. after the SSD was unplugged).
            backup_copy_latest ;;
        schedule)
            backup_schedule "${2:-status}" "${3:-21:00}" ;;
        backup-scheduled)
            # Run by the launchd job from `./prod.sh schedule`; never starts prod.
            backup_scheduled_run ;;
        schedule-prices)
            price_schedule "${2:-status}" "${3:-18:00}" ;;
        prices-scheduled)
            # Run by the launchd job from `./prod.sh schedule-prices`; never starts prod.
            prices_scheduled_run ;;
        report-email)
            report_email "${2:-status}" ;;
        savings-email)
            savings_email "${2:-status}" "${3:-1}" "${4:-09:00}" ;;
        savings-email-scheduled)
            # Run by the launchd job from `./prod.sh savings-email schedule`; never starts prod.
            savings_email_scheduled_run ;;
        deploy)
            cd "$SCRIPT_DIR"
            if [[ -n "$(git status --porcelain --untracked-files=no)" ]]; then
                echo "Uncommitted changes in tracked files; commit or stash them first:" >&2
                git status --short --untracked-files=no >&2
                exit 1
            fi
            "${DC[@]}" up -d db
            wait_for_db
            backup_create pre-deploy
            git fetch origin
            git checkout main
            git merge --ff-only origin/main
            # Hand over to the NEW prod.sh just pulled: the steps below then
            # always come from main, so a new deploy step (like the dbt build)
            # runs on this same deploy, never "next time".
            exec "$SCRIPT_DIR/prod.sh" deploy-finish ;;
        deploy-finish)
            # Second half of `deploy` (after backup + pull); not for direct use.
            cd "$SCRIPT_DIR"
            "${DC[@]}" build app dbt
            migrate_db no-backup
            "${DC[@]}" up -d app pgadmin
            run_dbt
            dbt_test
            echo ""
            echo "Deployed $(git log --oneline -1)"
            echo "  budget_streamlit → http://localhost:8501 (this computer only)" ;;
        restore)
            shift
            local run_dbt=true args=()
            while (($#)); do
                case "$1" in
                    --no-dbt) run_dbt=false; shift ;;
                    --tables) (($# >= 2)) || { echo "--tables needs table names" >&2; exit 2; }
                              args+=("$1" "$2"); shift 2 ;;
                    *) args+=("$1"); shift ;;
                esac
            done
            "${DC[@]}" up -d db
            wait_for_db
            backup_restore ${args[@]+"${args[@]}"}
            # An older backup may predate newer migrations: bring it up to date.
            migrate_db no-backup
            "${DC[@]}" up -d app pgadmin
            if $run_dbt; then
                if [[ "$RESTORE_MODE" == full ]]; then
                    "${DC[@]}" run --rm -T dbt dbt run --full-refresh
                else
                    "${DC[@]}" run --rm -T dbt dbt run
                fi
            else
                echo "Skipped dbt (--no-dbt). Run ./prod.sh dbt when ready."
            fi
            echo "Restore complete." ;;
        -h|--help|help)
            usage ;;
        *)
            usage
            exit 1 ;;
    esac
}

main "$@"; exit $?
