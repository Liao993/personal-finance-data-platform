-- migrate:up
-- Account types become four groups (2026-12-15), used to group accounts on
-- Investment Portfolio > By account and picked per account in Admin:
--   Cash            chequing, HISA, savings, notice accounts
--   Non-registered  taxable investment accounts
--   TFSA, RRSP
-- Old values are converted in place: Chequing / Savings -> Cash,
-- Investment -> Non-registered, Other -> not set. Accounts with no type get a
-- one-time guess from their name (TFSA / RRSP only); the owner checks every
-- type in Admin afterwards. Code never guesses a type from a name.

ALTER TABLE accounts DROP CONSTRAINT IF EXISTS chk_account_type;

UPDATE accounts SET account_type = 'Cash'
WHERE account_type IN ('Chequing', 'Savings');

UPDATE accounts SET account_type = 'Non-registered'
WHERE account_type = 'Investment';

UPDATE accounts SET account_type = NULL
WHERE account_type = 'Other';

UPDATE accounts SET account_type = 'TFSA'
WHERE account_type IS NULL AND name ILIKE '%tfsa%' AND name NOT ILIKE '%rrsp%';

UPDATE accounts SET account_type = 'RRSP'
WHERE account_type IS NULL AND name ILIKE '%rrsp%' AND name NOT ILIKE '%tfsa%';

ALTER TABLE accounts ADD CONSTRAINT chk_account_type
    CHECK (account_type IS NULL
           OR account_type IN ('Cash', 'Non-registered', 'TFSA', 'RRSP'));

-- migrate:down
-- No automatic undo. Restore a backup instead.
