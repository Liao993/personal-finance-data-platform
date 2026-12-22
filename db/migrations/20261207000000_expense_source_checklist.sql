-- migrate:up
-- Expense Source Checklist: one row per payment method and month whose
-- statement is entered (the tick on the checklist page). A missing row means
-- "not ticked". New table only: no existing row changes.
--
-- payment_method_id (not the name) so a rename in Admin keeps the ticks;
-- deleting a payment method also deletes its ticks.
CREATE TABLE IF NOT EXISTS expense_source_checklist (
    payment_method_id INTEGER     NOT NULL
        REFERENCES payment_methods (id) ON DELETE CASCADE,
    month             DATE        NOT NULL,
    checked_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (payment_method_id, month),
    -- Always the first day of the month.
    CONSTRAINT chk_checklist_month_start
        CHECK (month = date_trunc('month', month)::date)
);

COMMENT ON TABLE expense_source_checklist IS
    'Expense Source Checklist ticks: this payment method''s statement for this month is entered.';

-- migrate:down
DROP TABLE IF EXISTS expense_source_checklist;
