-- db/adopt_legacy.sql — run by prod.sh and dev.sh before `dbmate up`.
--
-- A database built before dbmate (tables exist, no migration recorded yet)
-- already went through 20261204000001_init_schema.sql when Postgres first
-- created it, possibly from an older version of that file. The old
-- `./prod.sh up` re-applied files 03 and later on every start, but never 01.
-- So 01 is recorded as applied here instead of being re-run; 03 and later
-- run once more through dbmate, exactly as the old restarts did.
--
-- On a new empty database, or one already managed by dbmate, this does nothing.
-- The checks are nested on purpose: one IF that also read schema_migrations
-- would fail on a database where that table does not exist yet.
DO $$
BEGIN
    IF to_regclass('public.expense') IS NULL THEN
        RETURN;  -- new empty database: dbmate builds everything
    END IF;
    IF to_regclass('public.schema_migrations') IS NULL THEN
        CREATE TABLE public.schema_migrations (version varchar(128) PRIMARY KEY);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM public.schema_migrations) THEN
        INSERT INTO public.schema_migrations (version)
        VALUES ('20261204000001')
        ON CONFLICT DO NOTHING;
        RAISE NOTICE 'Existing database: baseline 20261204000001_init_schema.sql recorded as applied.';
    END IF;
END $$;
