-- migrate:up
-- Turn on duplicate protection for expenses on every database.
--
-- unique_expense_ingestion_entry blocks a second expense with the same date,
-- payment method, item (lower/trimmed), amount and source notes. Fresh
-- databases get it from the baseline, but 05 skipped it on databases that held
-- duplicate rows (prod before 2026-12-05). Two real identical purchases need
-- different source notes (e.g. "2nd purchase").
--
-- If duplicates remain, this stops with an error and changes nothing: find them
-- with check_expense_duplicates.sql, fix them, then migrate again.
DO $$
DECLARE
    dup_groups integer;
BEGIN
    IF to_regclass('public.unique_expense_ingestion_entry') IS NOT NULL THEN
        RETURN;
    END IF;

    SELECT count(*) INTO dup_groups
    FROM (
        SELECT 1
        FROM expense
        GROUP BY date, COALESCE(payment_method, ''), lower(trim(items)), amount,
                 COALESCE(trim(source_notes), '')
        HAVING count(*) > 1
    ) d;

    IF dup_groups > 0 THEN
        RAISE EXCEPTION 'Cannot turn on expense duplicate protection: % group(s) of expense rows share date, payment method, item, amount and source notes. Nothing was changed.', dup_groups
            USING HINT = 'Delete the extra copies, or give real repeat purchases different source notes (e.g. "2nd purchase"), then run the migration again.';
    END IF;

    CREATE UNIQUE INDEX unique_expense_ingestion_entry
    ON expense (
        date,
        COALESCE(payment_method, ''),
        lower(trim(items)),
        amount,
        COALESCE(trim(source_notes), '')
    );
END
$$;

-- migrate:down
DROP INDEX IF EXISTS unique_expense_ingestion_entry;
