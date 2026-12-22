-- migrate:up
-- Classify fund-to-fund movements. Existing rows remain FALSE; no backfill.
ALTER TABLE transactions
    ADD COLUMN IF NOT EXISTS fund_transfer BOOLEAN NOT NULL DEFAULT FALSE;

COMMENT ON COLUMN transactions.fund_transfer IS
    'TRUE for fund balance movements created by Fund Transfer; excluded from real withdrawals and netted against deposits.';

-- migrate:down
-- Baseline migration: no automatic undo. Restore a backup instead.
