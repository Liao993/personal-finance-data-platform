-- migrate:up
-- Personal figures that used to be read from .env through app/utils/data.py.
--
-- app_settings: one row per known setting. Money in `amount`, dates in
-- `date_value`; a setting uses one of the two.
--   biweekly_income   default amount of the income forms
--   mortgage_total    original mortgage loan
--   mortgage_left     balance still owed (principal paid = total - left)
--   house_start_date  first month counted in the house averages
--                     (empty = the date of the first house expense)
-- mortgage_yearly: principal and interest paid per finished year. The current
--   year is worked out from the totals and is not stored.
--
-- The rows start at 0 / empty. The owner copies the real values from .env once
-- with `./prod.sh import-settings`. Existing rows are never changed here.

CREATE TABLE IF NOT EXISTS app_settings (
    key         VARCHAR(50)   PRIMARY KEY,
    amount      NUMERIC(14,2),
    date_value  DATE,
    description TEXT          NOT NULL DEFAULT '',
    updated_at  TIMESTAMPTZ   NOT NULL DEFAULT now(),
    CONSTRAINT chk_app_settings_key CHECK (key IN (
        'biweekly_income', 'mortgage_total', 'mortgage_left', 'house_start_date'
    )),
    CONSTRAINT chk_app_settings_one_value
        CHECK (amount IS NULL OR date_value IS NULL)
);

INSERT INTO app_settings (key, amount, description) VALUES
    ('biweekly_income', 0, 'Default amount of the income forms'),
    ('mortgage_total',  0, 'Original mortgage loan'),
    ('mortgage_left',   0, 'Mortgage balance still owed')
ON CONFLICT (key) DO NOTHING;

INSERT INTO app_settings (key, description) VALUES
    ('house_start_date', 'First month counted in the house averages')
ON CONFLICT (key) DO NOTHING;

CREATE TABLE IF NOT EXISTS mortgage_yearly (
    year       INTEGER       PRIMARY KEY,
    principal  NUMERIC(12,2) NOT NULL DEFAULT 0,
    interest   NUMERIC(12,2) NOT NULL DEFAULT 0,
    updated_at TIMESTAMPTZ   NOT NULL DEFAULT now(),
    CONSTRAINT chk_mortgage_yearly_year CHECK (year BETWEEN 1900 AND 2200)
);

-- migrate:down
-- No automatic undo. Restore a backup instead.
