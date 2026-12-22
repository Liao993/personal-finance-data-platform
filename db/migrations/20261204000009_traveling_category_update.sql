-- migrate:up
-- Rename the former travel sub-category without losing existing records.
UPDATE expense
SET traveling_category = 'Rental/Gas/Parking/Tolls'
WHERE traveling_category = 'Gas/Parking/Tolls';

-- migrate:down
-- Baseline migration: no automatic undo. Restore a backup instead.
