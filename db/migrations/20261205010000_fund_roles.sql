-- migrate:up
-- Fund roles: the saving reports need to know which fund is the retirement
-- fund, the medium-term fund, and so on. Until now the code typed the fund
-- names. Now each built-in fund carries a role, and the code looks the name
-- up by role, so a fund can be renamed in the app (Admin > Lists > Funds)
-- without a code change.
--
-- Backfill: the role goes to the fund whose name the code used so far. A
-- database without that fund simply has no fund for that role yet; the app
-- then falls back to the old name and the Funds tab shows a warning.
-- Existing transaction, income and expense rows are not changed.

ALTER TABLE fund_categories
    ADD COLUMN IF NOT EXISTS role VARCHAR(20);

ALTER TABLE fund_categories
    DROP CONSTRAINT IF EXISTS chk_fund_role;
ALTER TABLE fund_categories
    ADD CONSTRAINT chk_fund_role CHECK (role IS NULL OR role IN (
        'retirement', 'medium_term', 'travel', 'emergency', 'family', 'house'
    ));

-- At most one fund per role.
CREATE UNIQUE INDEX IF NOT EXISTS one_fund_per_role
    ON fund_categories (role) WHERE role IS NOT NULL;

UPDATE fund_categories f
SET role = r.role
FROM (VALUES
    ('Retirement Saving',  'retirement'),
    ('Medium-term Saving', 'medium_term'),
    ('Traveling Funds',    'travel'),
    ('Emergency Funds',    'emergency'),
    ('Family Support',    'family'),
    ('House',              'house')
) AS r(name, role)
WHERE f.name = r.name
  AND f.role IS NULL
  AND NOT EXISTS (SELECT 1 FROM fund_categories x WHERE x.role = r.role);

-- migrate:down
-- No automatic undo. Restore a backup instead.
