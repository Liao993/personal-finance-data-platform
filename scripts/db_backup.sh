#!/bin/bash
# =============================================================================
# scripts/db_backup.sh — backup and restore functions used by prod.sh.
# Sourced, not run on its own. Bash 3.2 compatible (macOS /bin/bash).
#
# The caller sets:
#   DC          array: the docker compose command for the stack (prod.sh sets it)
#   SCRIPT_DIR  the project folder
#   ENV_FILE    env file that may hold BACKUP_DIR=... (prod: .env.prod)
#
# A backup set is one timestamped folder outside the project:
#   <BACKUP_DIR>/2026-12-04_090000/
#       full.dump          whole database (schema + data), pg_dump custom format
#       <table>.sql.gz     data only, one file per app table (restore one table)
#       manifest.txt       what was saved, when, from which git commit
#       SHA256SUMS         checksums of the files above
#   <BACKUP_DIR>/latest -> newest manual or pre-deploy set
#
# Folders made by the older standalone backup.sh (table files + manifest, no
# full.dump) can still be restored: they are restored table by table.
# =============================================================================

# App tables saved one by one. full.dump always holds every table anyway.
BACKUP_TABLES="${BACKUP_TABLES:-income expense transactions portfolio_holdings portfolio_ticker_meta etf_prices retirement_account_limits retirement_account_limits_by_year}"
# Retention. Scheduled (automatic) sets are removed after BACKUP_KEEP_DAYS;
# manual, pre-deploy, pre-restore and old-script sets after
# BACKUP_KEEP_DAYS_MANUAL. The newest BACKUP_KEEP_MIN sets are always kept.
BACKUP_KEEP_DAYS="${BACKUP_KEEP_DAYS:-30}"
BACKUP_KEEP_DAYS_MANUAL="${BACKUP_KEEP_DAYS_MANUAL:-365}"
BACKUP_KEEP_MIN="${BACKUP_KEEP_MIN:-5}"
# These reference each other, so a table restore always loads all three together.
FINANCIAL_TABLES="income expense transactions"
BACKUP_SET_RE='^[0-9]{4}-[0-9]{2}-[0-9]{2}_[0-9]{6}$'

_bk_die() { echo "ERROR: $*" >&2; exit 1; }

# Run a command inside the db container. $POSTGRES_USER / $POSTGRES_DB are the
# container's own variables, so nothing here reads the env file's secrets.
_bk_db() { "${DC[@]}" exec -T db sh -lc "$@"; }
# Same, with no stdin (so it cannot swallow input meant for `read`).
_bk_db_q() { "${DC[@]}" exec -T db sh -lc "$@" < /dev/null; }

# Print the single value of a SQL query.
_bk_sql_value() {
    _bk_db_q 'psql -X -A -t -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "$1"' _ "$1"
}

_bk_db_running() {
    "${DC[@]}" ps -q db 2>/dev/null | grep -q . || _bk_die "The db service is not running."
}

# Read one KEY=value from the env file (only backup settings are read this way).
_bk_env_value() {
    local v=""
    if [[ -n "${ENV_FILE:-}" && -f "$ENV_FILE" ]]; then
        v="$(sed -n "s/^[[:space:]]*$1[[:space:]]*=[[:space:]]*//p" "$ENV_FILE" | tail -n 1)"
        v="${v%$'\r'}"; v="${v%\"}"; v="${v#\"}"; v="${v%\'}"; v="${v#\'}"
    fi
    case "$v" in "~"*) v="$HOME${v#\~}" ;; esac
    printf '%s' "$v"
}

# True when DIR is not on an external drive, or that drive is plugged in.
_bk_drive_ok() {
    case "$1" in
        /Volumes/?*)
            local rest="${1#/Volumes/}"
            mount | grep -qF " on /Volumes/${rest%%/*} (" ;;
        *) return 0 ;;
    esac
}

# Decide where backups live: $BACKUP_DIR, else BACKUP_DIR=... in the env file,
# else ~/personal_finance_backups. Never inside the project folder.
backup_resolve_dir() {
    local dir="${BACKUP_DIR:-}"
    [[ -n "$dir" ]] || dir="$(_bk_env_value BACKUP_DIR)"
    [[ -n "$dir" ]] || dir="$HOME/personal_finance_backups"
    case "$dir" in "~"*) dir="$HOME${dir#\~}" ;; esac
    # On an external drive (/Volumes/<name>/...), refuse when the drive is not
    # plugged in: otherwise mkdir would quietly create a look-alike folder on
    # the Mac's own disk.
    case "$dir" in
        /Volumes/?*)
            if ! _bk_drive_ok "$dir"; then
                local rest="${dir#/Volumes/}"
                _bk_die "Backup drive /Volumes/${rest%%/*} is not plugged in (BACKUP_DIR=$dir). Connect it and try again."
            fi
            ;;
    esac
    mkdir -p "$dir" || _bk_die "Cannot create backup folder: $dir"
    chmod 700 "$dir" 2>/dev/null || true
    dir="$(cd "$dir" && pwd -P)"
    local project
    project="$(cd "$SCRIPT_DIR" && pwd -P)"
    case "$dir/" in
        "$project"/*) _bk_die "BACKUP_DIR ($dir) is inside the project folder. Keep real data outside the repo: set BACKUP_DIR in .env.prod." ;;
    esac
    BACKUP_DIR="$dir"
}

# backup_create <label>
#   label: manual | scheduled | pre-deploy | pre-restore. pre-restore sets do not move `latest`.
#   A scheduled run saves nothing when the data equals the latest backup.
# Runs in a subshell so a failure removes the half-written folder and nothing else.
backup_create() (
    set -Eeuo pipefail
    umask 077
    local label="${1:-manual}"
    backup_resolve_dir
    _bk_db_running

    local ts final stage
    ts="$(date +%Y-%m-%d_%H%M%S)"
    final="$BACKUP_DIR/$ts"
    stage="$BACKUP_DIR/.backup_tmp_$ts"
    [[ ! -e "$final" && ! -e "$stage" ]] || _bk_die "Backup folder already exists: $final"
    mkdir "$stage"
    # shellcheck disable=SC2064
    trap "rm -rf '$stage'" EXIT

    echo "Backup ($label) -> $final"

    echo "  full.dump (whole database)..."
    _bk_db_q 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$stage/full.dump"
    [[ -s "$stage/full.dump" ]] || _bk_die "full.dump is empty"
    _bk_db 'pg_restore -l' < "$stage/full.dump" > /dev/null || _bk_die "full.dump failed validation (pg_restore -l)"
    echo "    OK ($(du -h "$stage/full.dump" | cut -f1))"

    local saved="" skipped="" table
    for table in $BACKUP_TABLES; do
        [[ "$table" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || _bk_die "Invalid table name: $table"
        if [[ -z "$(_bk_sql_value "SELECT to_regclass('public.$table')")" ]]; then
            echo "  $table: not in this database, skipped"
            skipped="$skipped $table"
            continue
        fi
        _bk_db_q 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --table="public.$1" --data-only --column-inserts --no-owner --no-acl' _ "$table" \
            | gzip > "$stage/$table.sql.gz"
        gzip -t "$stage/$table.sql.gz" || _bk_die "gzip check failed for $table"
        echo "  $table.sql.gz OK ($(du -h "$stage/$table.sql.gz" | cut -f1))"
        saved="$saved $table"
    done

    # Fingerprint of the app data (uncompressed table dumps). A scheduled run
    # whose data matches the latest backup is skipped, so daily runs do not
    # fill the folder with identical copies.
    local data_hash="" latest_hash=""
    # (pg_dump writes a random \restrict key into every file; it is left out.)
    data_hash="$(for table in $saved; do gunzip -c "$stage/$table.sql.gz"; done \
        | grep -v -e '^\\restrict ' -e '^\\unrestrict ' | shasum -a 256 | cut -d' ' -f1)"
    if [[ -f "$BACKUP_DIR/latest/manifest.txt" ]]; then
        latest_hash="$(sed -n 's/^data_hash=//p' "$BACKUP_DIR/latest/manifest.txt")"
    fi
    if [[ "$label" == "scheduled" && -n "$latest_hash" && "$data_hash" == "$latest_hash" ]]; then
        echo "No data changed since the latest backup ($(basename "$(cd "$BACKUP_DIR/latest" && pwd -P)")); nothing saved."
        exit 0
    fi

    {
        echo "timestamp=$ts"
        echo "label=$label"
        echo "database=$(_bk_db_q 'echo "$POSTGRES_DB"')"
        echo "git_commit=$(git -C "$SCRIPT_DIR" rev-parse --short HEAD 2>/dev/null || echo unknown)"
        echo "full_dump=full.dump"
        echo "tables=${saved# }"
        echo "skipped=${skipped# }"
        echo "data_hash=$data_hash"
        echo "status=COMPLETE"
    } > "$stage/manifest.txt"
    # List the files by name: a database without app tables has no .sql.gz.
    (cd "$stage" && shasum -a 256 full.dump $(for table in $saved; do echo "./$table.sql.gz"; done) manifest.txt > SHA256SUMS)

    mv "$stage" "$final"
    trap - EXIT
    if [[ "$label" != "pre-restore" ]]; then
        ln -sfn "$final" "$BACKUP_DIR/latest"
    fi
    echo "Backup complete: $final"
    backup_prune
    backup_copy_set "$final" || echo "WARNING: the second copy failed; the main backup above is fine."
)

# Second copy of a finished set in BACKUP_COPY_DIR (e.g. an external SSD),
# when that is set in the environment or the env file. Skipped with a warning
# when the drive is not plugged in; `./prod.sh backup-copy` catches up later.
backup_copy_set() (
    set -Eeuo pipefail
    local src="$1" copy_dir name
    copy_dir="${BACKUP_COPY_DIR:-}"
    [[ -n "$copy_dir" ]] || copy_dir="$(_bk_env_value BACKUP_COPY_DIR)"
    [[ -n "$copy_dir" ]] || return 0
    if ! _bk_drive_ok "$copy_dir"; then
        echo "Second copy skipped: the drive for $copy_dir is not plugged in. Run ./prod.sh backup-copy later."
        return 0
    fi
    mkdir -p "$copy_dir"
    chmod 700 "$copy_dir" 2>/dev/null || true
    copy_dir="$(cd "$copy_dir" && pwd -P)"
    [[ "$copy_dir" != "$BACKUP_DIR" ]] || _bk_die "BACKUP_COPY_DIR is the same folder as BACKUP_DIR"
    case "$copy_dir/" in "$(cd "$SCRIPT_DIR" && pwd -P)"/*) _bk_die "BACKUP_COPY_DIR is inside the project folder" ;; esac
    name="$(basename "$src")"
    if [[ -d "$copy_dir/$name" ]]; then
        echo "Second copy already exists: $copy_dir/$name"
        return 0
    fi
    # shellcheck disable=SC2064
    trap "rm -rf '$copy_dir/.copy_tmp_$name'" EXIT
    cp -Rp "$src" "$copy_dir/.copy_tmp_$name"
    if [[ -f "$copy_dir/.copy_tmp_$name/SHA256SUMS" ]]; then
        (cd "$copy_dir/.copy_tmp_$name" && shasum -a 256 -c --quiet SHA256SUMS) || _bk_die "Second copy failed its checksum check"
    fi
    mv "$copy_dir/.copy_tmp_$name" "$copy_dir/$name"
    trap - EXIT
    if [[ "$(sed -n 's/^label=//p' "$copy_dir/$name/manifest.txt" 2>/dev/null)" != "pre-restore" ]]; then
        ln -sfn "$copy_dir/$name" "$copy_dir/latest"
    fi
    echo "Second copy: $copy_dir/$name"
    BACKUP_DIR="$copy_dir" BACKUP_PROTECT="" backup_prune
)

# Copy the latest set to BACKUP_COPY_DIR (for when the drive was unplugged).
backup_copy_latest() {
    backup_resolve_dir
    [[ -L "$BACKUP_DIR/latest" ]] || _bk_die "No latest backup in $BACKUP_DIR yet. Run ./prod.sh dump first."
    [[ -n "${BACKUP_COPY_DIR:-}$(_bk_env_value BACKUP_COPY_DIR)" ]] || _bk_die "Set BACKUP_COPY_DIR in .env.prod first (e.g. a folder on your SSD)."
    backup_copy_set "$(cd "$BACKUP_DIR/latest" && pwd -P)"
}

# Remove old timestamp folders. Keeps the newest BACKUP_KEEP_MIN, the `latest`
# target and $BACKUP_PROTECT (the set being restored). Touches nothing else.
backup_prune() {
    [[ "$BACKUP_KEEP_DAYS" =~ ^[0-9]+$ && "$BACKUP_KEEP_DAYS_MANUAL" =~ ^[0-9]+$ && "$BACKUP_KEEP_MIN" =~ ^[0-9]+$ ]] \
        || _bk_die "BACKUP_KEEP_DAYS / BACKUP_KEEP_DAYS_MANUAL / BACKUP_KEEP_MIN must be numbers"
    local latest="" n=0 dir base keep_days
    [[ -L "$BACKUP_DIR/latest" ]] && latest="$(cd "$BACKUP_DIR/latest" 2>/dev/null && pwd -P || true)"
    for dir in $(ls -1 "$BACKUP_DIR" | sort -r); do
        base="$dir"
        [[ "$base" =~ $BACKUP_SET_RE && -d "$BACKUP_DIR/$base" ]] || continue
        n=$((n + 1))
        ((n > BACKUP_KEEP_MIN)) || continue
        dir="$BACKUP_DIR/$base"
        [[ "$dir" == "$latest" || "$dir" == "${BACKUP_PROTECT:-}" ]] && continue
        keep_days="$BACKUP_KEEP_DAYS_MANUAL"
        if [[ "$(sed -n 's/^label=//p' "$dir/manifest.txt" 2>/dev/null)" == "scheduled" ]]; then
            keep_days="$BACKUP_KEEP_DAYS"
        fi
        if [[ -n "$(find "$dir" -maxdepth 0 -mtime "+$keep_days")" ]]; then
            echo "  Removing expired backup: $base"
            rm -rf "$dir"
        fi
    done
}

backup_list() {
    backup_resolve_dir
    echo "Backups in $BACKUP_DIR:"
    local latest="" dir label kind
    [[ -L "$BACKUP_DIR/latest" ]] && latest="$(basename "$(cd "$BACKUP_DIR/latest" 2>/dev/null && pwd -P || echo none)")"
    for dir in $(ls -1 "$BACKUP_DIR" | sort -r); do
        [[ "$dir" =~ $BACKUP_SET_RE && -d "$BACKUP_DIR/$dir" ]] || continue
        label="$(sed -n 's/^label=//p' "$BACKUP_DIR/$dir/manifest.txt" 2>/dev/null)"
        if [[ -f "$BACKUP_DIR/$dir/full.dump" ]]; then kind="full+tables"; else kind="tables only"; fi
        printf '  %s  %-11s  %-12s %s\n' "$dir" "${label:-old script}" "$kind" "$([[ "$dir" == "$latest" ]] && echo '<- latest')"
    done
}

# backup_restore [latest|TIMESTAMP|FOLDER|FILE.dump] [--tables "a b"]
#   No --tables: replace the whole database from full.dump.
#   --tables:    replace only those tables (income/expense/transactions go together)
#                from the per-table files, in one transaction.
# Takes a pre-restore safety backup first. Stops the app while loading.
# Sets RESTORE_MODE=full|tables for the caller.
backup_restore() {
    local src_arg="" tables_override=""
    while (($#)); do
        case "$1" in
            --tables) (($# >= 2)) || _bk_die "--tables needs table names"; tables_override="$2"; shift 2 ;;
            *) [[ -z "$src_arg" ]] || _bk_die "Unexpected argument: $1"; src_arg="$1"; shift ;;
        esac
    done
    backup_resolve_dir

    # --- Find the backup ---
    local src="" dump_file=""
    if [[ -z "$src_arg" || "$src_arg" == "latest" ]]; then
        [[ -L "$BACKUP_DIR/latest" ]] || _bk_die "No 'latest' backup in $BACKUP_DIR. Run ./prod.sh dump or name a backup."
        src="$(cd "$BACKUP_DIR/latest" && pwd -P)"
    elif [[ -d "$src_arg" ]]; then
        src="$(cd "$src_arg" && pwd -P)"
    elif [[ -d "$BACKUP_DIR/$src_arg" ]]; then
        src="$BACKUP_DIR/$src_arg"
    elif [[ -f "$src_arg" && "$src_arg" == *.dump ]]; then
        dump_file="$(cd "$(dirname "$src_arg")" && pwd -P)/$(basename "$src_arg")"
    else
        _bk_die "Backup not found: $src_arg (see ./prod.sh backups)"
    fi

    local manifest_tables=""
    if [[ -n "$src" ]]; then
        [[ -f "$src/manifest.txt" ]] || _bk_die "manifest.txt missing in $src"
        manifest_tables="$(sed -n 's/^tables=//p' "$src/manifest.txt")"
        if [[ -f "$src/SHA256SUMS" ]]; then
            (cd "$src" && shasum -a 256 -c --quiet SHA256SUMS) || _bk_die "Checksum mismatch in $src: files are damaged"
        fi
        [[ -z "$tables_override" && -f "$src/full.dump" ]] && dump_file="$src/full.dump"
    fi
    [[ -n "$tables_override" && -z "$src" ]] && _bk_die "--tables needs a backup folder, not a single .dump file"

    # --- Decide what to load ---
    local ordered="" table
    if [[ -n "$dump_file" ]]; then
        RESTORE_MODE=full
    else
        RESTORE_MODE=tables
        local requested="${tables_override:-$manifest_tables}"
        [[ -n "$requested" ]] || _bk_die "No tables selected"
        for table in $requested; do
            [[ "$table" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || _bk_die "Invalid table name: $table"
            [[ " $manifest_tables " == *" $table "* ]] || _bk_die "'$table' is not in this backup (has: $manifest_tables)"
        done
        for table in $FINANCIAL_TABLES; do
            if [[ " $requested " == *" income "* || " $requested " == *" expense "* || " $requested " == *" transactions "* ]]; then
                [[ " $manifest_tables " == *" $table "* ]] || _bk_die "Restoring the financial tables needs $table, which this backup lacks"
                ordered="$ordered $table"
            fi
        done
        for table in $requested; do
            [[ " $ordered " == *" $table "* ]] || ordered="$ordered $table"
        done
        ordered="${ordered# }"
        for table in $ordered; do
            [[ -s "$src/$table.sql.gz" ]] || _bk_die "Missing file: $src/$table.sql.gz"
            gzip -t "$src/$table.sql.gz" || _bk_die "Damaged file: $src/$table.sql.gz"
        done
    fi

    # --- Confirm ---
    echo "============================================================"
    echo "Restore from : ${dump_file:-$src}"
    echo "Database     : $(_bk_db_q 'echo "$POSTGRES_DB"')  (compose project ${DC_PROJECT:-?})"
    if [[ "$RESTORE_MODE" == full ]]; then
        echo "Mode         : FULL - every table is replaced"
    else
        echo "Mode         : tables - only these are replaced: $ordered"
    fi
    echo "A safety backup of the current data is taken first."
    echo "============================================================"
    local confirm=""
    read -rp "Type 'restore' to continue: " confirm || true
    [[ "$confirm" == "restore" ]] || { echo "Aborted."; exit 0; }

    # --- Safety backup, then stop writers ---
    BACKUP_PROTECT="$src" backup_create pre-restore || _bk_die "Safety backup failed; nothing was restored."
    echo "Stopping app while restoring..."
    "${DC[@]}" stop app dbt > /dev/null 2>&1 || true

    if [[ "$RESTORE_MODE" == full ]]; then
        echo "Restoring the whole database (one transaction)..."
        _bk_db 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner --no-acl --single-transaction --exit-on-error' < "$dump_file" \
            || _bk_die "pg_restore failed; the transaction was rolled back, data is unchanged."
        # A backup made before dbmate has no schema_migrations table, so the
        # current one would wrongly say every migration is already applied.
        # Drop it: the next `migrate` re-checks all migrations (the baseline
        # files are safe to re-run) and records them again.
        if ! _bk_db 'pg_restore -l' < "$dump_file" | grep -q ' TABLE public schema_migrations '; then
            echo "This backup is from before dbmate: migrations will be checked again."
            _bk_sql_value 'DROP TABLE IF EXISTS public.schema_migrations' > /dev/null
        fi
    else
        # One psql session, one transaction: user triggers off (the backup already
        # holds their results), truncate, load, triggers back on, commit.
        # Any error rolls everything back, triggers included.
        local qualified="" fin_selected=false
        for table in $ordered; do
            qualified="$qualified, public.\"$table\""
            [[ " $FINANCIAL_TABLES " == *" $table "* ]] && fin_selected=true
        done
        qualified="${qualified#, }"
        echo "Restoring tables (one transaction): $ordered"
        {
            echo '\set ON_ERROR_STOP on'
            for table in $ordered; do echo "ALTER TABLE public.\"$table\" DISABLE TRIGGER USER;"; done
            echo "TRUNCATE TABLE $qualified;"
            for table in $ordered; do gunzip -c "$src/$table.sql.gz"; echo; done
            for table in $ordered; do echo "ALTER TABLE public.\"$table\" ENABLE TRIGGER USER;"; done
        } | _bk_db 'psql -X --quiet -v ON_ERROR_STOP=1 --single-transaction -U "$POSTGRES_USER" -d "$POSTGRES_DB"' > /dev/null \
            || _bk_die "Table restore failed; the transaction was rolled back, data is unchanged. (A table outside the selection may reference one of them: add it to --tables.)"
        # Per-table data dumps may not move id sequences: set each to the max id.
        _bk_db 'psql -X --quiet -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' > /dev/null <<SQL
DO \$\$
DECLARE r RECORD;
BEGIN
  FOR r IN
    SELECT c.relname AS tbl, a.attname AS col, pg_get_serial_sequence(format('public.%I', c.relname), a.attname) AS seq
    FROM pg_class c JOIN pg_attribute a ON a.attrelid = c.oid
    WHERE c.relnamespace = 'public'::regnamespace AND a.attnum > 0 AND NOT a.attisdropped
      AND c.relname = ANY (string_to_array('$ordered', ' '))
  LOOP
    IF r.seq IS NOT NULL THEN
      EXECUTE format('SELECT setval(%L, COALESCE((SELECT max(%I) FROM public.%I), 0) + 1, false)', r.seq, r.col, r.tbl);
    END IF;
  END LOOP;
END \$\$;
SQL
        for table in $ordered; do
            echo "  $table: $(_bk_sql_value "SELECT count(*) FROM public.\"$table\"") rows"
        done
        $fin_selected && echo "  (income, expense and transactions were restored together)"
    fi
    echo "Restore loaded from ${dump_file:-$src}"
}
