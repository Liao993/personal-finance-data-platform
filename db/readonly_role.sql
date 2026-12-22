-- db/readonly_role.sql — read-only login for ad hoc SQL (pgAdmin, DBeaver).
--
-- Run by dev.sh and prod.sh after every migrate (also after a restore), like:
--   psql -v ro_password="$READONLY_DB_PASSWORD" -f db/readonly_role.sql
-- It is safe to run any number of times.
--
-- Why a script and not a dbmate migration: a migration runs once, but backups
-- are restored with --no-acl, which drops every GRANT. Running this after each
-- migrate puts the grants back, and the password comes from .env, never from
-- the repository.
--
-- budget_readonly can:
--   * connect, and SELECT every table and view in public and the dbt schemas,
--     including tables created later (migrations, dbt runs: default privileges);
-- and cannot:
--   * INSERT, UPDATE, DELETE, TRUNCATE, create tables or change the schema.
-- READONLY_DB_PASSWORD empty -> the role exists but cannot log in.
\set ON_ERROR_STOP on

-- psql does not expand :variables inside $$ blocks, so pass the password
-- through a session setting (cleared again at the end; never printed).
SELECT set_config('app.readonly_password', :'ro_password', false) \gset ignored_

DO $$
DECLARE
    pw text := current_setting('app.readonly_password', true);
    s  text;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'budget_readonly') THEN
        CREATE ROLE budget_readonly NOLOGIN;
    END IF;
    ALTER ROLE budget_readonly NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
    -- Second safety net: every transaction starts read-only.
    ALTER ROLE budget_readonly SET default_transaction_read_only = on;
    -- A runaway query stops after 2 minutes.
    ALTER ROLE budget_readonly SET statement_timeout = '120s';

    IF coalesce(pw, '') = '' THEN
        ALTER ROLE budget_readonly NOLOGIN PASSWORD NULL;
        RAISE NOTICE 'budget_readonly: no READONLY_DB_PASSWORD set, login disabled.';
    ELSE
        EXECUTE format('ALTER ROLE budget_readonly LOGIN PASSWORD %L', pw);
    END IF;

    EXECUTE format('GRANT CONNECT ON DATABASE %I TO budget_readonly', current_database());

    -- Postgres 14 lets every role create tables in public; only the app user should.
    REVOKE CREATE ON SCHEMA public FROM PUBLIC;

    -- Existing schemas (public + dbt's): read everything in them.
    FOR s IN
        SELECT nspname FROM pg_namespace
        WHERE nspname NOT LIKE 'pg\_%' AND nspname <> 'information_schema'
    LOOP
        EXECUTE format('GRANT USAGE ON SCHEMA %I TO budget_readonly', s);
        EXECUTE format('GRANT SELECT ON ALL TABLES IN SCHEMA %I TO budget_readonly', s);
    END LOOP;

    -- Future tables, views and schemas made by this (the app's) user.
    ALTER DEFAULT PRIVILEGES GRANT SELECT ON TABLES TO budget_readonly;
    ALTER DEFAULT PRIVILEGES GRANT USAGE ON SCHEMAS TO budget_readonly;
END $$;

SELECT set_config('app.readonly_password', '', false) \gset ignored_
