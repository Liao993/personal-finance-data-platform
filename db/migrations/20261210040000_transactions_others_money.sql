-- migrate:up
-- Plain deposits and withdrawals (owner decision 2026-12-10, see
-- MONEY_RULES.md): money that lands in my account but is not mine (a damage
-- deposit, a loan from a friend), and giving it back. Recorded on the
-- Transactions page > Deposit / Withdrawal, into any fund. No income or
-- expense row: it is never income, and giving it back is never spending.
--
-- The flag marks those rows so the reports can tell them apart from the
-- automatic Emergency "adjustment" and old hand-made rows. Only adds a
-- FALSE-by-default column; no existing row changes.

ALTER TABLE transactions
    ADD COLUMN IF NOT EXISTS others_money BOOLEAN NOT NULL DEFAULT FALSE;

-- migrate:down
-- No automatic undo. Restore a backup instead.
