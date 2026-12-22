-- migrate:up
-- Travel "me vs others" no longer comes from traveler counts. It comes from
-- the fund each travel expense was withdrawn from (see app/utils/travel_paid_by.py):
-- the travel fund (or no withdrawal) = me, any other fund = others.
-- So the two traveler-count columns go away. No other column or row changes.
--
-- Before deploying, the owner checks old per-person split trips with
-- finance-app/trips_with_per_person_split.sql; the values stay in backups.
--
-- The dbt view intermediate_expenses_with_summary selects e.*, so it depends
-- on these columns. Views outside public (dbt's schema) are dropped here and
-- rebuilt by `dbt run`, which ./prod.sh deploy runs after migrating. A view in
-- public that uses them would stop the migration instead (none does).
DO $$
DECLARE
    v record;
BEGIN
    FOR v IN
        SELECT DISTINCT n.nspname AS view_schema, c.relname AS view_name
        FROM pg_depend d
        JOIN pg_rewrite r ON r.oid = d.objid
        JOIN pg_class c ON c.oid = r.ev_class
        JOIN pg_namespace n ON n.oid = c.relnamespace
        JOIN pg_attribute a ON a.attrelid = d.refobjid AND a.attnum = d.refobjsubid
        WHERE d.classid = 'pg_rewrite'::regclass
          AND d.refobjid = 'public.expense'::regclass
          AND a.attname IN ('amount_for_number_of_travelers', 'paid_for_number_of_travlerers')
          AND c.oid <> 'public.expense'::regclass
    LOOP
        IF v.view_schema = 'public' THEN
            RAISE EXCEPTION 'View public.% uses a traveler-count column; update it first.', v.view_name;
        END IF;
        RAISE NOTICE 'Dropping view %.% (dbt run rebuilds it).', v.view_schema, v.view_name;
        EXECUTE format('DROP VIEW IF EXISTS %I.%I CASCADE', v.view_schema, v.view_name);
    END LOOP;
END
$$;

ALTER TABLE expense DROP COLUMN IF EXISTS amount_for_number_of_travelers;
ALTER TABLE expense DROP COLUMN IF EXISTS paid_for_number_of_travlerers;

-- migrate:down
-- Columns come back empty; the old values are only in backups.
ALTER TABLE expense ADD COLUMN IF NOT EXISTS amount_for_number_of_travelers INTEGER;
ALTER TABLE expense ADD COLUMN IF NOT EXISTS paid_for_number_of_travlerers INTEGER;
