-- migrate:up
-- Permanently link the two rows created by an account or fund transfer.
-- Existing rows remain NULL and use the editor's legacy matching fallback.
ALTER TABLE transactions
    ADD COLUMN IF NOT EXISTS transfer_group_id UUID;

CREATE INDEX IF NOT EXISTS transactions_transfer_group_id_idx
    ON transactions (transfer_group_id)
    WHERE transfer_group_id IS NOT NULL;

-- migrate:down
-- Baseline migration: no automatic undo. Restore a backup instead.
