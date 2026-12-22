-- migrate:up
-- expense_categories.chart_key: a fixed key the Historical Stats charts and the
-- Statement Viewer use to find a category (grocery, car, ...). The code asks
-- for a key and gets the category's current name, so renaming a category in
-- Admin keeps it in its chart line, colour and KPI. One category per key.
-- Backfilled from the names the charts used until now; rows that already
-- have a key are left alone, so running this again changes nothing.

ALTER TABLE expense_categories ADD COLUMN IF NOT EXISTS chart_key VARCHAR(30);

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'chk_expense_chart_key'
          AND conrelid = 'expense_categories'::regclass
    ) THEN
        ALTER TABLE expense_categories ADD CONSTRAINT chk_expense_chart_key CHECK (
            chart_key IS NULL OR chart_key IN (
                'grocery', 'food_outside', 'household_goods', 'cell_phone', 'gas',
                'donation', 'gifts', 'exercise', 'special_savings',
                'transportation', 'education', 'car'
            )
        );
    END IF;
END $$;

CREATE UNIQUE INDEX IF NOT EXISTS one_expense_category_per_chart_key
    ON expense_categories (chart_key) WHERE chart_key IS NOT NULL;

UPDATE expense_categories ec
SET chart_key = k.chart_key
FROM (VALUES
    ('Grocery', 'grocery'), ('Food Outside', 'food_outside'),
    ('Household Goods', 'household_goods'), ('Cell Phone', 'cell_phone'),
    ('Gas', 'gas'), ('Donation', 'donation'), ('Gifts', 'gifts'),
    ('Exercise', 'exercise'), ('Special Savings', 'special_savings'),
    ('Transportation', 'transportation'), ('Education', 'education'),
    ('Car', 'car')
) AS k(name, chart_key)
WHERE ec.name = k.name
  AND ec.chart_key IS NULL
  AND NOT EXISTS (
      SELECT 1 FROM expense_categories other WHERE other.chart_key = k.chart_key
  );

-- migrate:down
-- No automatic undo. Restore a backup instead.
