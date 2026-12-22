-- migrate:up
-- Travel categories by where you paid (Stage 2b).
--
-- PDF upload files travel lines under two travel categories: hotel bookings
-- and everything else. Their names were fixed in the code ('Hotel' and
-- 'Food'), so Admin could not rename them. Now each is a tick on the
-- travel category list (one category each), so you can rename Hotel to
-- "Hotel / Stay" and Food to "Dining" in Admin and upload follows.
--
-- Add only: two new columns, ticked on the categories named Hotel and Food
-- if they exist. No expense row changes.

ALTER TABLE travel_categories
    ADD COLUMN IF NOT EXISTS is_upload_hotel BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS is_upload_other BOOLEAN NOT NULL DEFAULT FALSE;

CREATE UNIQUE INDEX IF NOT EXISTS travel_categories_one_upload_hotel
    ON travel_categories (is_upload_hotel) WHERE is_upload_hotel;
CREATE UNIQUE INDEX IF NOT EXISTS travel_categories_one_upload_other
    ON travel_categories (is_upload_other) WHERE is_upload_other;

UPDATE travel_categories SET is_upload_hotel = TRUE
WHERE name = 'Hotel'
  AND NOT EXISTS (SELECT 1 FROM travel_categories WHERE is_upload_hotel);
UPDATE travel_categories SET is_upload_other = TRUE
WHERE name = 'Food'
  AND NOT EXISTS (SELECT 1 FROM travel_categories WHERE is_upload_other);

-- migrate:down
-- On dev: DROP INDEX travel_categories_one_upload_hotel,
-- travel_categories_one_upload_other; ALTER TABLE travel_categories DROP
-- COLUMN is_upload_hotel, DROP COLUMN is_upload_other.
