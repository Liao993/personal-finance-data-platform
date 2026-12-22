-- migrate:up
-- Fund types, saving %, orders and default-fund pickers (owner decision
-- 2026-12-13, thread "Redesign savings split with percentage funds").
--
-- Until now the reports found special funds by a role, and each role could
-- belong to one fund only. From now on:
--   * fund_type   one of 8 fixed types; many funds can share a type. Reports
--                 use the type, never a fund's name.
--   * saving_pct  % of the month's saving that goes to this fund (Monthly
--                 Saving). All funds together: 0 (not set yet) or 100.
--   * adjust_order  1, 2, 3 ...: fund #1 takes the leftover cent and later
--                 edits of a saved month; short months cut funds in this order.
--   * display_order  where the fund shows in tables and lists (left to right,
--                 top to bottom). Display only.
--   * is_trip_fund / is_house_deposit_fund / is_cover_fund  the three jobs
--                 that need exactly one fund: default fund for Traveling
--                 expenses, where the monthly home deposit goes, and where the
--                 short-month Emergency "- adjustment" withdrawal comes from.
--
-- Backfill from today's roles (fund_settings_from_roles below). No fund is
-- created and no transaction, income or expense row changes. The old role
-- column stays for now (it is no longer read) and is dropped in a later
-- migration.

ALTER TABLE fund_categories
    ADD COLUMN IF NOT EXISTS fund_type             VARCHAR(20)  NOT NULL DEFAULT 'other',
    ADD COLUMN IF NOT EXISTS saving_pct            NUMERIC(5,2) NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS adjust_order          SMALLINT,
    ADD COLUMN IF NOT EXISTS display_order         SMALLINT,
    ADD COLUMN IF NOT EXISTS is_trip_fund          BOOLEAN      NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS is_house_deposit_fund BOOLEAN      NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS is_cover_fund         BOOLEAN      NOT NULL DEFAULT FALSE;

ALTER TABLE fund_categories DROP CONSTRAINT IF EXISTS chk_fund_type;
ALTER TABLE fund_categories ADD CONSTRAINT chk_fund_type CHECK (fund_type IN (
    'emergency', 'short_term', 'medium_term', 'long_term',
    'family', 'house', 'loans', 'other'
));
ALTER TABLE fund_categories DROP CONSTRAINT IF EXISTS chk_saving_pct;
ALTER TABLE fund_categories ADD CONSTRAINT chk_saving_pct
    CHECK (saving_pct >= 0 AND saving_pct <= 100);
ALTER TABLE fund_categories DROP CONSTRAINT IF EXISTS chk_adjust_order;
ALTER TABLE fund_categories ADD CONSTRAINT chk_adjust_order
    CHECK (adjust_order IS NULL OR adjust_order >= 1);
ALTER TABLE fund_categories DROP CONSTRAINT IF EXISTS chk_display_order;
ALTER TABLE fund_categories ADD CONSTRAINT chk_display_order
    CHECK (display_order IS NULL OR display_order >= 0);

CREATE UNIQUE INDEX IF NOT EXISTS one_fund_per_adjust_order
    ON fund_categories (adjust_order) WHERE adjust_order IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS one_trip_fund
    ON fund_categories (is_trip_fund) WHERE is_trip_fund;
CREATE UNIQUE INDEX IF NOT EXISTS one_house_deposit_fund
    ON fund_categories (is_house_deposit_fund) WHERE is_house_deposit_fund;
CREATE UNIQUE INDEX IF NOT EXISTS one_cover_fund
    ON fund_categories (is_cover_fund) WHERE is_cover_fund;


-- Fill the new settings from the old roles. Only fills what is still empty
-- (type 'other', no picker ticked, no order), so running it twice changes
-- nothing. The dev seed calls it after inserting its funds.
CREATE OR REPLACE FUNCTION fund_settings_from_roles()
RETURNS VOID AS $$
BEGIN
    UPDATE fund_categories SET fund_type = CASE role
            WHEN 'emergency'   THEN 'emergency'
            WHEN 'travel'      THEN 'short_term'
            WHEN 'medium_term' THEN 'medium_term'
            WHEN 'retirement'  THEN 'long_term'
            WHEN 'family'     THEN 'family'
            WHEN 'house'       THEN 'house'
            WHEN 'loans'       THEN 'loans'
        END
    WHERE fund_type = 'other' AND role IS NOT NULL;

    -- A fund named like the built-in loans fund without a role.
    UPDATE fund_categories SET fund_type = 'loans'
    WHERE fund_type = 'other' AND name = 'Loans out'
      AND NOT EXISTS (SELECT 1 FROM fund_categories WHERE fund_type = 'loans');

    IF NOT EXISTS (SELECT 1 FROM fund_categories WHERE is_trip_fund) THEN
        UPDATE fund_categories SET is_trip_fund = TRUE WHERE role = 'travel';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM fund_categories WHERE is_house_deposit_fund) THEN
        UPDATE fund_categories SET is_house_deposit_fund = TRUE WHERE role = 'house';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM fund_categories WHERE is_cover_fund) THEN
        UPDATE fund_categories SET is_cover_fund = TRUE WHERE role = 'emergency';
    END IF;

    -- Today's rule: Travel absorbs edits; short months cut
    -- Travel -> Medium-term -> Retirement -> Emergency.
    IF NOT EXISTS (SELECT 1 FROM fund_categories WHERE adjust_order IS NOT NULL) THEN
        UPDATE fund_categories SET adjust_order = CASE role
                WHEN 'travel' THEN 1 WHEN 'medium_term' THEN 2
                WHEN 'retirement' THEN 3 WHEN 'emergency' THEN 4 END
        WHERE role IN ('travel', 'medium_term', 'retirement', 'emergency');
    END IF;

    -- Short-term funds first, long-term after, House and Loans out last.
    UPDATE fund_categories f SET display_order = o.n * 10
    FROM (
        SELECT id, row_number() OVER (ORDER BY
            array_position(ARRAY['emergency', 'short_term', 'medium_term', 'long_term',
                                 'family', 'other', 'house', 'loans']::varchar[], fund_type),
            lower(name)) AS n
        FROM fund_categories
    ) o
    WHERE f.id = o.id AND f.display_order IS NULL;
END;
$$ LANGUAGE plpgsql;

SELECT fund_settings_from_roles();


-- The database helpers that used to read roles now read types and pickers,
-- so the triggers keep working unchanged:
--   travel -> trip fund, house -> house deposit fund, emergency -> cover fund,
--   retirement / medium_term / family / loans -> first fund of that type.
CREATE OR REPLACE FUNCTION fund_name_for_role(p_role TEXT, p_default TEXT)
RETURNS TEXT AS $$
    SELECT COALESCE(
        (SELECT f.name FROM fund_categories f
         WHERE CASE p_role
                 WHEN 'travel'      THEN f.is_trip_fund
                 WHEN 'house'       THEN f.is_house_deposit_fund
                 WHEN 'emergency'   THEN f.is_cover_fund
                 WHEN 'retirement'  THEN f.fund_type = 'long_term'
                 WHEN 'medium_term' THEN f.fund_type = 'medium_term'
                 WHEN 'family'     THEN f.fund_type = 'family'
                 WHEN 'loans'       THEN f.fund_type = 'loans'
                 ELSE FALSE
               END
         ORDER BY f.display_order NULLS LAST, f.name
         LIMIT 1),
        p_default
    );
$$ LANGUAGE sql STABLE;

CREATE OR REPLACE FUNCTION travel_fund_name()
RETURNS TEXT AS $$
    SELECT fund_name_for_role('travel', 'Traveling Funds');
$$ LANGUAGE sql STABLE;

-- migrate:down
-- No automatic undo. Restore a backup instead.
