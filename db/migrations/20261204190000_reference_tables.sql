-- migrate:up
-- Reference (lookup) tables for the lists that used to live in app/utils/data.py
-- and .env: expense categories, travel categories, accounts, fund categories
-- and payment methods.
--
-- Nothing here changes existing rows. The fact tables keep their text columns
-- (expense.category, transactions.account_name, ...). These tables are filled
-- from:
--   1. the generic category lists the app already uses (no personal data), and
--   2. every value already stored in each database (sync_reference_lists()),
--      so prod gets its real account and fund names from its own rows and no
--      real name is ever written in this file.
--
-- Rows are never deleted: set is_active = FALSE to hide a value from dropdowns
-- while old records keep it. Safe to run more than once (IF NOT EXISTS,
-- ON CONFLICT DO NOTHING).

CREATE TABLE IF NOT EXISTS expense_categories (
    id            SERIAL       PRIMARY KEY,
    name          VARCHAR(255) NOT NULL UNIQUE,
    -- Group used by dbt / reports (was the get_summary_category macro).
    summary_group VARCHAR(50)  NOT NULL DEFAULT 'Daily Expenses',
    sort_order    INTEGER      NOT NULL DEFAULT 1000,
    is_active     BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at    TIMESTAMPTZ  NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS travel_categories (
    id         SERIAL       PRIMARY KEY,
    name       VARCHAR(255) NOT NULL UNIQUE,
    sort_order INTEGER      NOT NULL DEFAULT 1000,
    is_active  BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ  NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS accounts (
    id                  SERIAL       PRIMARY KEY,
    name                VARCHAR(255) NOT NULL UNIQUE,
    -- Filled in by the owner (settings page later); unknown for backfilled rows.
    account_type        VARCHAR(20),
    -- The account that pays fund-covered expenses. At most one.
    is_default_spending BOOLEAN      NOT NULL DEFAULT FALSE,
    sort_order          INTEGER      NOT NULL DEFAULT 1000,
    is_active           BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at          TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT chk_account_type
        CHECK (account_type IS NULL
               OR account_type IN ('Chequing', 'Savings', 'TFSA', 'RRSP', 'Investment', 'Other'))
);

CREATE UNIQUE INDEX IF NOT EXISTS one_default_spending_account
    ON accounts (is_default_spending) WHERE is_default_spending;

CREATE TABLE IF NOT EXISTS fund_categories (
    id         SERIAL       PRIMARY KEY,
    name       VARCHAR(255) NOT NULL UNIQUE,
    sort_order INTEGER      NOT NULL DEFAULT 1000,
    is_active  BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ  NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS payment_methods (
    id               SERIAL       PRIMARY KEY,
    name             VARCHAR(255) NOT NULL UNIQUE,
    -- Which PDF statement parser reads this card's statements (code names in
    -- app/modules/upload_pdf/pipeline/pipeline.py), or NULL for none.
    statement_parser VARCHAR(50),
    sort_order       INTEGER      NOT NULL DEFAULT 1000,
    is_active        BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at       TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT chk_statement_parser
        CHECK (statement_parser IS NULL OR statement_parser IN ('Bank_A', 'Bank_B', 'Bank_C'))
);

-- Generic expense categories (same list and order as data.py today, plus
-- House, which the house-expense ETL writes) and
-- their report group (same rules as the dbt get_summary_category macro).
INSERT INTO expense_categories (name, summary_group, sort_order) VALUES
    ('Grocery',         'Daily Expenses',     10),
    ('Food Outside',    'Daily Expenses',     20),
    ('Household Goods', 'Daily Expenses',     30),
    ('Cell Phone',      'Daily Expenses',     40),
    ('Gas',             'Daily Expenses',     50),
    ('Donation',        'Donation and Gifts', 60),
    ('Gifts',           'Donation and Gifts', 70),
    ('Medicine',        'Daily Expenses',     80),
    ('Exercise',        'Daily Expenses',     90),
    ('Special Savings',  'Special Savings',    100),
    ('Transportation',  'Daily Expenses',    110),
    ('Education',       'Education',         120),
    ('Traveling',       'Traveling',         130),
    ('Fun/Tickets',     'Daily Expenses',    140),
    ('Clothing',        'Daily Expenses',    150),
    ('Liquor',          'Daily Expenses',    160),
    ('Others',          'Daily Expenses',    170),
    ('Car',             'Daily Expenses',    180),
    ('Technology',      'Daily Expenses',    190),
    ('House',           'House',             200)
ON CONFLICT (name) DO NOTHING;

INSERT INTO travel_categories (name, sort_order) VALUES
    ('Flight',                   10),
    ('Hotel',                    20),
    ('Public Transportation',    30),
    ('Gift',                     40),
    ('Rental/Gas/Parking/Tolls', 50),
    ('Food',                     60),
    ('Tickets',                  70),
    ('Others',                   80)
ON CONFLICT (name) DO NOTHING;

-- Generic payment methods. Card names come from each database's own rows.
INSERT INTO payment_methods (name, sort_order) VALUES
    ('eTransfer',         910),
    ('Debit Card',        920),
    ('Cash',              930),
    ('Account Deduction', 940)
ON CONFLICT (name) DO NOTHING;

-- Adds every value already used in the data that is missing from a list.
-- Never changes or removes an existing list row. Returns how many it added.
-- The dev seed calls it after loading; the owner can call it on prod any time:
--   SELECT sync_reference_lists();
CREATE OR REPLACE FUNCTION sync_reference_lists()
RETURNS INTEGER AS $$
DECLARE
    v_added   INTEGER := 0;
    v_count   INTEGER;
BEGIN
    INSERT INTO expense_categories (name, summary_group)
    SELECT DISTINCT btrim(category),
           CASE btrim(category)
               WHEN 'House' THEN 'House'
               WHEN 'Special Savings' THEN 'Special Savings'
               WHEN 'Education' THEN 'Education'
               WHEN 'Traveling' THEN 'Traveling'
               WHEN 'Donation' THEN 'Donation and Gifts'
               WHEN 'Gifts' THEN 'Donation and Gifts'
               ELSE 'Daily Expenses'
           END
    FROM expense
    WHERE btrim(coalesce(category, '')) <> ''
    ON CONFLICT (name) DO NOTHING;
    GET DIAGNOSTICS v_count = ROW_COUNT;
    v_added := v_added + v_count;

    INSERT INTO travel_categories (name)
    SELECT DISTINCT btrim(traveling_category)
    FROM expense
    WHERE btrim(coalesce(traveling_category, '')) <> ''
    ON CONFLICT (name) DO NOTHING;
    GET DIAGNOSTICS v_count = ROW_COUNT;
    v_added := v_added + v_count;

    INSERT INTO accounts (name)
    SELECT DISTINCT btrim(v) FROM (
        SELECT account_name AS v FROM transactions
        UNION ALL SELECT transfer_to_account FROM transactions
        UNION ALL SELECT deposit_account FROM income
        UNION ALL SELECT account_name FROM portfolio_holdings
    ) used
    WHERE btrim(coalesce(v, '')) <> ''
    ON CONFLICT (name) DO NOTHING;
    GET DIAGNOSTICS v_count = ROW_COUNT;
    v_added := v_added + v_count;

    INSERT INTO fund_categories (name)
    SELECT DISTINCT btrim(v) FROM (
        SELECT fund_category AS v FROM transactions
        UNION ALL SELECT fund_category FROM income
        UNION ALL SELECT target_fund_category FROM expense
        UNION ALL SELECT split_fund_category_1 FROM expense
    ) used
    WHERE btrim(coalesce(v, '')) <> ''
    ON CONFLICT (name) DO NOTHING;
    GET DIAGNOSTICS v_count = ROW_COUNT;
    v_added := v_added + v_count;

    INSERT INTO payment_methods (name, statement_parser)
    SELECT DISTINCT btrim(payment_method),
           CASE WHEN btrim(payment_method) IN ('Bank_A', 'Bank_B', 'Bank_C')
                THEN btrim(payment_method) END
    FROM expense
    WHERE btrim(coalesce(payment_method, '')) <> ''
    ON CONFLICT (name) DO NOTHING;
    GET DIAGNOSTICS v_count = ROW_COUNT;
    v_added := v_added + v_count;

    RETURN v_added;
END;
$$ LANGUAGE plpgsql;

SELECT sync_reference_lists();

-- migrate:down
-- No automatic undo (CI also runs this file with plain psql, so no statements
-- here). The fact tables are untouched; to undo on dev, drop the five tables
-- and sync_reference_lists().
