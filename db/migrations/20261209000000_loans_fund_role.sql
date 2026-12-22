-- migrate:up
-- New fund role "loans": the fund that holds money lent to other people
-- (owner decision 2026-12-09, see MONEY_RULES.md). A fund transfer INTO it is
-- spending paid from savings in the year it goes out; a transfer back OUT of
-- it is a loan repaid. Like the house fund, it is left out of Current Saving.
--
-- Only the allowed role values change. A fund already named 'Loans out' gets
-- the role; otherwise the owner creates the fund in Admin > Lists > Funds and
-- picks the role. No transaction, income or expense row is changed.

ALTER TABLE fund_categories
    DROP CONSTRAINT IF EXISTS chk_fund_role;
ALTER TABLE fund_categories
    ADD CONSTRAINT chk_fund_role CHECK (role IS NULL OR role IN (
        'retirement', 'medium_term', 'travel', 'emergency', 'family', 'house', 'loans'
    ));

UPDATE fund_categories
SET role = 'loans'
WHERE name = 'Loans out'
  AND role IS NULL
  AND NOT EXISTS (SELECT 1 FROM fund_categories x WHERE x.role = 'loans');

-- migrate:down
-- No automatic undo. Restore a backup instead.
