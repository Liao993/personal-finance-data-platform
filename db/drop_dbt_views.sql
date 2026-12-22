-- db/drop_dbt_views.sql — drop dbt's views before migrations run.
--
-- Postgres refuses to drop or retype a column that a view uses, and every dbt
-- model is a view on the app tables. So dev.sh and prod.sh run this right
-- before `dbmate up` (only when a migration is pending), then `dbt run`
-- rebuilds the views afterwards. Pages that read dbt show a "not built yet"
-- message for the few seconds in between.
--
-- Drops VIEWS only, never a table: the fund settings history (a dbt snapshot
-- table) and the dbt test failure tables keep their rows. Only schemas whose
-- name starts with "dbt" (dbt_budget, dbt_budget_dev, ...) are touched, never
-- public. Safe to run any number of times; changes no data.
\set ON_ERROR_STOP on

DO $$
DECLARE
    v record;
    dropped int := 0;
BEGIN
    FOR v IN
        SELECT c.oid, n.nspname, c.relname
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE c.relkind IN ('v', 'm')
          AND n.nspname LIKE 'dbt%'
          AND n.nspname <> 'public'
        ORDER BY n.nspname, c.relname
    LOOP
        -- A CASCADE from an earlier view may already have dropped this one.
        IF EXISTS (SELECT 1 FROM pg_class WHERE oid = v.oid) THEN
            EXECUTE format('DROP %s IF EXISTS %I.%I CASCADE',
                           CASE WHEN (SELECT relkind FROM pg_class WHERE oid = v.oid) = 'm'
                                THEN 'MATERIALIZED VIEW' ELSE 'VIEW' END,
                           v.nspname, v.relname);
            dropped := dropped + 1;
        END IF;
    END LOOP;
    RAISE NOTICE 'Dropped % dbt view(s); dbt run rebuilds them after the migrations.', dropped;
END $$;
