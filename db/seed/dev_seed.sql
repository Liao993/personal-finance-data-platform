-- =============================================================================
-- db/seed/dev_seed.sql — Development sample data (fake). Loaded by
-- ./dev.sh after `dbmate up`; never a migration and never run on prod.
-- Uses the app's own category, travel category and payment-method names, so
-- the reference lists (expense_categories, ...) match the sample rows.
-- Fake account and fund names are listed in the INSERTs below.
--
-- =============================================================================

-- SAFETY GUARD: this file empties tables (TRUNCATE) and must never run on prod.
-- It runs only on a database marked as development:
--   ALTER DATABASE <db> SET app.environment = 'development';
-- dev.sh and CI set that mark; prod never has it. Anywhere else this stops
-- with an error before any row is touched.
-- psql: stop at the first error. (pgAdmin cannot run this line, so there the
-- whole script fails and nothing changes.)
\set ON_ERROR_STOP on
-- One transaction: if the guard fails in a tool that does not stop on errors,
-- every later statement is refused too ("current transaction is aborted").
BEGIN;
-- Sample rows are loaded before the lists they name (sync_reference_lists()
-- fills the lists below): the name foreign keys are checked at COMMIT.
SET CONSTRAINTS ALL DEFERRED;

DO $guard$
BEGIN
    IF coalesce(current_setting('app.environment', true), '') <> 'development' THEN
        RAISE EXCEPTION 'dev_seed.sql refused: database "%" is not marked as development. Nothing was changed.', current_database()
            USING HINT = 'Load the fake data with ./dev.sh up or ./dev.sh restart. Never run this file on prod.';
    END IF;
END
$guard$;

-- Re-running this file should restore the sample dataset, not append to it.
-- This keeps `./dev.sh restart` deterministic for screenshots and demos.
TRUNCATE TABLE transactions, expense, income,
               portfolio_holdings, portfolio_ticker_meta, etf_prices,
               retirement_account_limits, retirement_account_limits_by_year
               RESTART IDENTITY CASCADE;

-- -----------------------------------------------------------------------
-- INCOME (100 rows)
-- -----------------------------------------------------------------------
INSERT INTO income (date, amount, source, regular, notes) VALUES
('2024-01-15', 4200.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2024-01-29', 4200.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2024-01-20', 850.00,  'Freelance',   FALSE, 'Data dashboard project'),
('2024-01-31', 120.00,  'Dividend',    FALSE, 'ETF quarterly dividend'),
('2024-02-12', 4200.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2024-02-26', 4200.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2024-02-14', 600.00,  'Freelance',   FALSE, 'SQL training session'),
('2024-02-28', 85.00,   'Dividend',    FALSE, 'Bank stock dividend'),
('2024-03-11', 4200.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2024-03-25', 4200.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2024-03-15', 1200.00, 'Freelance',   FALSE, 'ETL pipeline build'),
('2024-03-31', 200.00,  'Tax Refund',  FALSE, 'Federal tax refund'),
('2024-04-08', 4200.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2024-04-22', 4200.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2024-04-10', 450.00,  'Freelance',   FALSE, 'Data cleaning script'),
('2024-04-30', 130.00,  'Dividend',    FALSE, 'ETF quarterly dividend'),
('2024-05-06', 4200.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2024-05-21', 4200.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2024-05-15', 750.00,  'Freelance',   FALSE, 'Streamlit app build'),
('2024-05-31', 90.00,   'Dividend',    FALSE, 'Bank stock dividend'),
('2024-06-03', 4200.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2024-06-17', 4200.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2024-06-20', 1500.00, 'Bonus',       FALSE, 'Performance bonus Q2'),
('2024-06-28', 110.00,  'Dividend',    FALSE, 'Telecom stock dividend'),
('2024-07-08', 4200.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2024-07-22', 4200.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2024-07-12', 900.00,  'Freelance',   FALSE, 'Dashboard refresh'),
('2024-07-31', 135.00,  'Dividend',    FALSE, 'ETF quarterly dividend'),
('2024-08-05', 4200.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2024-08-19', 4200.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2024-08-22', 500.00,  'Side Hustle', FALSE, 'Writing and consulting'),
('2024-08-31', 95.00,   'Dividend',    FALSE, 'Bank stock dividend'),
('2024-09-03', 4200.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2024-09-17', 4200.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2024-09-10', 1100.00, 'Freelance',   FALSE, 'dbt project setup'),
('2024-09-30', 145.00,  'Dividend',    FALSE, 'ETF quarterly dividend'),
('2024-10-07', 4200.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2024-10-21', 4200.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2024-10-15', 400.00,  'Side Hustle', FALSE, 'Technical writing'),
('2024-10-31', 88.00,   'Dividend',    FALSE, 'Bank stock dividend'),
('2024-11-04', 4200.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2024-11-18', 4200.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2024-11-20', 2000.00, 'Bonus',       FALSE, 'Year-end performance bonus'),
('2024-11-30', 115.00,  'Dividend',    FALSE, 'Telecom stock dividend'),
('2024-12-02', 4200.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2024-12-16', 4200.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2024-12-20', 650.00,  'Freelance',   FALSE, 'Year-end data audit'),
('2024-12-31', 160.00,  'Dividend',    FALSE, 'ETF quarterly dividend'),
('2025-01-13', 4350.00, 'Salary',      TRUE,  'Bi-weekly pay (post-raise)'),
('2025-01-27', 4350.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2025-01-18', 780.00,  'Freelance',   FALSE, 'New client onboarding'),
('2025-01-31', 125.00,  'Dividend',    FALSE, 'ETF quarterly dividend'),
('2025-02-10', 4350.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2025-02-24', 4350.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2025-02-15', 500.00,  'Side Hustle', FALSE, 'Consulting sessions'),
('2025-02-28', 92.00,   'Dividend',    FALSE, 'Bank stock dividend'),
('2025-03-10', 4350.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2025-03-24', 4350.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2025-03-12', 1400.00, 'Freelance',   FALSE, 'Full pipeline build'),
('2025-03-28', 350.00,  'Tax Refund',  FALSE, 'Provincial tax refund'),
('2025-03-31', 155.00,  'Dividend',    FALSE, 'ETF quarterly dividend'),
('2025-04-07', 4350.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2025-04-21', 4350.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2025-04-16', 600.00,  'Freelance',   FALSE, 'Training delivery'),
('2025-04-30', 100.00,  'Dividend',    FALSE, 'Bank stock dividend'),
('2025-05-05', 4350.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2025-05-19', 4350.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2025-05-10', 850.00,  'Freelance',   FALSE, 'Dashboard v2 build'),
('2025-05-31', 108.00,  'Dividend',    FALSE, 'Telecom stock dividend'),
('2025-06-02', 4350.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2025-06-16', 4350.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2025-06-25', 2500.00, 'Bonus',       FALSE, 'Performance bonus H1'),
('2025-06-30', 140.00,  'Dividend',    FALSE, 'ETF quarterly dividend'),
('2025-07-07', 4350.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2025-07-21', 4350.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2025-07-14', 700.00,  'Side Hustle', FALSE, 'Writing and consulting'),
('2025-07-31', 98.00,   'Dividend',    FALSE, 'Bank stock dividend'),
('2025-08-04', 4350.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2025-08-18', 4350.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2025-08-20', 1600.00, 'Freelance',   FALSE, 'Data quality framework'),
('2025-08-31', 165.00,  'Dividend',    FALSE, 'ETF quarterly dividend'),
('2025-09-02', 4350.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2025-09-15', 4350.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2025-09-10', 450.00,  'Side Hustle', FALSE, 'Online course revenue'),
('2025-09-30', 112.00,  'Dividend',    FALSE, 'Bank stock dividend'),
('2025-10-06', 4350.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2025-10-20', 4350.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2025-10-12', 900.00,  'Freelance',   FALSE, 'Analytics review'),
('2025-10-31', 170.00,  'Dividend',    FALSE, 'ETF quarterly dividend'),
('2025-11-03', 4350.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2025-11-17', 4350.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2025-11-18', 2200.00, 'Bonus',       FALSE, 'Year-end performance bonus'),
('2025-11-28', 118.00,  'Dividend',    FALSE, 'Telecom stock dividend'),
('2025-12-01', 4350.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2025-12-15', 4350.00, 'Salary',      TRUE,  'Bi-weekly pay'),
('2025-12-20', 750.00,  'Freelance',   FALSE, 'Year-end reporting'),
('2025-12-31', 180.00,  'Dividend',    FALSE, 'ETF quarterly dividend');

-- Every income goes to the chequing account, as the app does for new income.
-- None of it is excluded from monthly saving, so no income gets a linked
-- "income deposit" transaction (only excluded income does).
UPDATE income SET deposit_account = 'Main Chequing' WHERE deposit_account IS NULL;

-- Two incomes EXCLUDED from monthly saving and deposited straight into a
-- TFSA. The income trigger creates one linked "income deposit" transaction
-- for each (the only income that is linked to the ledger).
INSERT INTO income (date, amount, source, regular, notes,
                    deposit_account, exclude_from_monthly, fund_category) VALUES
('2024-06-28', 1500.00, 'Bonus',     FALSE, 'Bonus straight to TFSA',   'TFSA Growth', TRUE, 'Retirement Saving'),
('2025-03-14', 900.00,  'Tax refund', FALSE, 'Refund invested in TFSA', 'TFSA Growth', TRUE, 'Retirement Saving');


-- -----------------------------------------------------------------------
-- EXPENSE (100 rows)
-- -----------------------------------------------------------------------
INSERT INTO expense (date, items, amount, category, source_notes, payment_method, traveling_category, trip, house_category) VALUES
('2024-01-05', 'Weekly groceries',              185.40, 'Grocery',     'Superstore',       'Debit Card',       NULL,         NULL, NULL),
('2024-01-08', 'Internet bill',                  85.00, 'House',     'ISP',              'Credit Card', NULL,         NULL, 'Internet'),
('2024-01-10', 'Lunch',                          24.50, 'Food Outside',        'Thai Restaurant',  'Credit Card', NULL,         NULL, NULL),
('2024-01-12', 'Bus pass',                       65.00, 'Transportation',     'Transit',          'Debit Card',       NULL,         NULL, NULL),
('2024-01-15', 'Streaming subscription',         18.99, 'Technology',  'Streaming Service','Credit Card', NULL,         NULL, NULL),
('2024-01-18', 'Weekly groceries',              162.30, 'Grocery',     'Superstore',       'Debit Card',       NULL,         NULL, NULL),
('2024-01-20', 'Coffee and pastry',               9.75, 'Food Outside',        'Coffee Shop',      'Debit Card',       NULL,         NULL, NULL),
('2024-01-22', 'Gym membership',                 45.00, 'Exercise',    'Gym',              'Credit Card', NULL,         NULL, NULL),
('2024-01-25', 'Dinner for two',                 78.00, 'Food Outside',        'Sushi Restaurant', 'Credit Card', NULL,         NULL,    NULL),
('2024-01-28', 'Electricity bill',              110.00, 'House',     'Electric Co.',     'Debit Card',       NULL,         NULL, 'Electricity'),
('2024-02-02', 'Weekly groceries',              198.75, 'Grocery',     'Superstore',       'Debit Card',       NULL,         NULL, NULL),
('2024-02-05', 'Music + cloud subscription',     27.98, 'Technology',  'Music/Cloud',      'Credit Card', NULL,         NULL, NULL),
('2024-02-08', 'Lunch',                          18.00, 'Food Outside',        'Vietnamese Place',  'Debit Card',      NULL,         NULL, NULL),
('2024-02-10', 'Pharmacy',                       34.20, 'Medicine',    'Pharmacy',         'Debit Card',       NULL,         NULL, NULL),
('2024-02-14', 'Valentine dinner',              120.00, 'Food Outside',        'Fine Dining',      'Credit Card', NULL,         NULL,    NULL),
('2024-02-18', 'Weekly groceries',              175.60, 'Grocery',     'Superstore',       'Debit Card',       NULL,         NULL, NULL),
('2024-02-22', 'Online shopping - accessories',  52.40, 'Household Goods',      'Online Store',     'Credit Card', NULL,         NULL, NULL),
('2024-02-28', 'Internet bill',                  85.00, 'House',     'ISP',              'Credit Card', NULL,         NULL, 'Internet'),
('2024-03-03', 'Weekly groceries',              210.20, 'Grocery',     'Superstore',       'Debit Card',       NULL,         NULL, NULL),
('2024-03-07', 'Coffee and snacks',              22.50, 'Food Outside',        'Coffee Shop',      'Credit Card', NULL,         NULL, NULL),
('2024-03-12', 'Dentist checkup',               180.00, 'Medicine',    'Dental Clinic',    'Debit Card',       NULL,         NULL, NULL),
('2024-03-15', 'Books',                          68.00, 'Household Goods',      'Online Store',     'Credit Card', NULL,         NULL, NULL),
('2024-03-18', 'Weekly groceries',              188.90, 'Grocery',     'Superstore',       'Debit Card',       NULL,         NULL, NULL),
('2024-03-22', 'Electricity bill',              125.50, 'House',     'Electric Co.',     'Debit Card',       NULL,         NULL, 'Electricity'),
('2024-03-25', 'Streaming subscription',         18.99, 'Technology',  'Streaming Service','Credit Card', NULL,         NULL, NULL),
('2024-03-28', 'Dinner out',                     65.00, 'Food Outside',        'Italian Bistro',   'Credit Card', NULL,         NULL, NULL),
('2024-04-04', 'Weekly groceries',              195.40, 'Grocery',     'Superstore',       'Debit Card',       NULL,         NULL, NULL),
('2024-04-08', 'Bus pass',                       65.00, 'Transportation',     'Transit',          'Debit Card',       NULL,         NULL, NULL),
('2024-04-10', 'Gym membership',                 45.00, 'Exercise',    'Gym',              'Credit Card', NULL,         NULL, NULL),
('2024-04-14', 'Return flight',                 310.00, 'Traveling',        'Airline',          'Credit Card', 'Flight',     'Ottawa-042024',    NULL),
('2024-04-15', 'Hotel 2 nights',                280.00, 'Traveling',        'Hotel',            'Credit Card', 'Hotel',      'Ottawa-042024',    NULL),
('2024-04-16', 'Meals on trip',                  95.00, 'Traveling',        'Various',          'Credit Card', 'Food',       'Ottawa-042024',    NULL),
('2024-04-20', 'Weekly groceries',              172.80, 'Grocery',     'Superstore',       'Debit Card',       NULL,         NULL, NULL),
('2024-04-25', 'Internet bill',                  85.00, 'House',     'ISP',              'Credit Card', NULL,         NULL, 'Internet'),
('2024-04-28', 'Desk accessory',                 89.99, 'Household Goods',      'Online Store',     'Credit Card', NULL,         NULL, NULL),
('2024-05-03', 'Weekly groceries',              201.60, 'Grocery',     'Superstore',       'Debit Card',       NULL,         NULL, NULL),
('2024-05-06', 'Music + cloud subscription',     27.98, 'Technology',  'Music/Cloud',      'Credit Card', NULL,         NULL, NULL),
('2024-05-10', 'Lunch at cafe',                  35.00, 'Food Outside',        'Cafe',             'Debit Card',       NULL,         NULL, NULL),
('2024-05-15', 'Electricity bill',               98.20, 'House',     'Electric Co.',     'Debit Card',       NULL,         NULL, 'Electricity'),
('2024-05-18', 'Weekly groceries',              183.50, 'Grocery',     'Superstore',       'Debit Card',       NULL,         NULL, NULL),
('2024-05-22', 'Sports equipment',              145.00, 'Household Goods',      'Sports Store',     'Credit Card', NULL,         NULL, NULL),
('2024-05-25', 'Group dinner x4',               180.00, 'Food Outside',        'Restaurant',       'Credit Card', NULL,         NULL,    NULL),
('2024-05-28', 'Streaming subscription',         18.99, 'Technology',  'Streaming Service','Credit Card', NULL,         NULL, NULL),
('2024-06-01', 'Weekly groceries',              193.70, 'Grocery',     'Superstore',       'Debit Card',       NULL,         NULL, NULL),
('2024-06-05', 'Bus pass',                       65.00, 'Transportation',     'Transit',          'Debit Card',       NULL,         NULL, NULL),
('2024-06-08', 'Gym membership',                 45.00, 'Exercise',    'Gym',              'Credit Card', NULL,         NULL, NULL),
('2024-06-12', 'Farmers market',                 42.00, 'Grocery',     'Local Market',     'Debit Card',       NULL,         NULL, NULL),
('2024-06-18', 'Internet bill',                  85.00, 'House',     'ISP',              'Credit Card', NULL,         NULL, 'Internet'),
('2024-06-22', 'Event ticket',                   85.00, 'Fun/Tickets', 'Event Venue',      'Credit Card', NULL,         NULL, NULL),
('2024-06-28', 'Electricity bill',               88.50, 'House',     'Electric Co.',     'Debit Card',       NULL,         NULL, 'Electricity'),
('2024-07-04', 'Weekly groceries',              207.30, 'Grocery',     'Superstore',       'Debit Card',       NULL,         NULL, NULL),
('2024-07-08', 'Return flight - group trip',    520.00, 'Traveling',        'Airline',          'Credit Card', 'Flight',     'Vancouver-072024',    NULL),
('2024-07-09', 'Rental car 7 days',             680.00, 'Traveling',        'Car Rental',       'Credit Card', 'Rental/Gas/Parking/Tolls', 'Vancouver-072024',    NULL),
('2024-07-09', 'Airbnb 3 nights',               540.00, 'Traveling',        'Airbnb',           'Credit Card', 'Hotel',      'Vancouver-072024',    NULL),
('2024-07-12', 'Airbnb mountain 2 nights',      380.00, 'Traveling',        'Airbnb',           'Credit Card', 'Hotel',      'Vancouver-072024',    NULL),
('2024-07-14', 'Meals on road trip',            420.00, 'Traveling',        'Various',          'Credit Card', 'Food',       'Vancouver-072024',    NULL),
('2024-07-16', 'Winery tour x2',                180.00, 'Traveling',        'Winery',           'Credit Card', 'Tickets'   , 'Vancouver-072024',    NULL),
('2024-07-20', 'Weekly groceries',              178.90, 'Grocery',     'Superstore',       'Debit Card',       NULL,         NULL, NULL),
('2024-07-25', 'Music + cloud subscription',     27.98, 'Technology',  'Music/Cloud',      'Credit Card', NULL,         NULL, NULL),
('2024-07-28', 'Pharmacy - travel supplies',     48.60, 'Medicine',    'Pharmacy',         'Debit Card',       NULL,         NULL, NULL),
('2024-08-03', 'Weekly groceries',              215.40, 'Grocery',     'Superstore',       'Debit Card',       NULL,         NULL, NULL),
('2024-08-08', 'Bus pass',                       65.00, 'Transportation',     'Transit',          'Debit Card',       NULL,         NULL, NULL),
('2024-08-12', 'Gym membership',                 45.00, 'Exercise',    'Gym',              'Credit Card', NULL,         NULL, NULL),
('2024-08-15', 'Birthday dinner x6',            240.00, 'Food Outside',        'Restaurant',       'Credit Card', NULL,         NULL,    NULL),
('2024-08-18', 'Internet bill',                  85.00, 'House',     'ISP',              'Credit Card', NULL,         NULL, 'Internet'),
('2024-08-22', 'Streaming subscription',         18.99, 'Technology',  'Streaming Service','Credit Card', NULL,         NULL, NULL),
('2024-08-25', 'Weekly groceries',              190.20, 'Grocery',     'Superstore',       'Debit Card',       NULL,         NULL, NULL),
('2024-08-28', 'Electricity bill',               94.30, 'House',     'Electric Co.',     'Debit Card',       NULL,         NULL, 'Electricity'),
('2024-09-04', 'Weekly groceries',              204.80, 'Grocery',     'Superstore',       'Debit Card',       NULL,         NULL, NULL),
('2024-09-09', 'Online course',                  29.99, 'Household Goods',      'Learning Platform','Credit Card', NULL,         NULL, NULL),
('2024-09-12', 'Lunch',                          28.50, 'Food Outside',        'Various',          'Debit Card',       NULL,         NULL, NULL),
('2024-09-15', 'Farmers market',                 38.00, 'Grocery',     'Local Market',     'Debit Card',       NULL,         NULL, NULL),
('2024-09-18', 'Music + cloud subscription',     27.98, 'Technology',  'Music/Cloud',      'Credit Card', NULL,         NULL, NULL),
('2024-09-22', 'Pharmacy - prescription',        45.00, 'Medicine',    'Pharmacy',         'Debit Card',       NULL,         NULL, NULL),
('2024-09-25', 'Internet bill',                  85.00, 'House',     'ISP',              'Credit Card', NULL,         NULL, 'Internet'),
('2024-09-28', 'Date night dinner',              92.00, 'Food Outside',        'Fine Dining',      'Credit Card', NULL,         NULL,    NULL),
('2024-10-05', 'Weekly groceries',              196.50, 'Grocery',     'Superstore',       'Debit Card',       NULL,         NULL, NULL),
('2024-10-08', 'Bus pass',                       65.00, 'Transportation',     'Transit',          'Debit Card',       NULL,         NULL, NULL),
('2024-10-10', 'Gym membership',                 45.00, 'Exercise',    'Gym',              'Credit Card', NULL,         NULL, NULL),
('2024-10-14', 'Flight - west coast',           680.00, 'Traveling',        'Airline',          'Credit Card', 'Flight',     'Seattle-102024',    NULL),
('2024-10-15', 'Hotel 4 nights',                920.00, 'Traveling',        'Hotel',            'Credit Card', 'Hotel',      'Seattle-102024',    NULL),
('2024-10-16', 'Meals on trip',                 310.00, 'Traveling',        'Various',          'Credit Card', 'Food',       'Seattle-102024',    NULL),
('2024-10-17', 'Activities + events',           150.00, 'Traveling',        'Various',          'Credit Card', 'Tickets'   , 'Seattle-102024',    NULL),
('2024-10-22', 'Streaming subscription',         18.99, 'Technology',  'Streaming Service','Credit Card', NULL,         NULL, NULL),
('2024-10-25', 'Weekly groceries',              188.70, 'Grocery',     'Superstore',       'Debit Card',       NULL,         NULL, NULL),
('2024-10-28', 'Electricity bill',              115.40, 'House',     'Electric Co.',     'Debit Card',       NULL,         NULL, 'Electricity'),
('2024-11-04', 'Weekly groceries',              209.30, 'Grocery',     'Superstore',       'Debit Card',       NULL,         NULL, NULL),
('2024-11-08', 'Winter gear',                   134.99, 'Household Goods',      'Online Store',     'Credit Card', NULL,         NULL, NULL),
('2024-11-12', 'Breakfast meeting',              31.00, 'Food Outside',        'Coffee Shop',      'Debit Card',       NULL,         NULL, NULL),
('2024-11-15', 'Internet bill',                  85.00, 'House',     'ISP',              'Credit Card', NULL,         NULL, 'Internet'),
('2024-11-18', 'Music + cloud subscription',     27.98, 'Technology',  'Music/Cloud',      'Credit Card', NULL,         NULL, NULL),
('2024-11-22', 'Gym membership',                 45.00, 'Exercise',    'Gym',              'Credit Card', NULL,         NULL, NULL),
('2024-11-25', 'Weekly groceries',              192.80, 'Grocery',     'Superstore',       'Debit Card',       NULL,         NULL, NULL),
('2024-11-28', 'Electricity bill',              128.60, 'House',     'Electric Co.',     'Debit Card',       NULL,         NULL, 'Electricity'),
('2024-12-03', 'Weekly groceries',              221.40, 'Grocery',     'Superstore',       'Debit Card',       NULL,         NULL, NULL),
('2024-12-06', 'Bus pass',                       65.00, 'Transportation',     'Transit',          'Debit Card',       NULL,         NULL, NULL),
('2024-12-10', 'Holiday gift shopping',         285.00, 'Household Goods',      'Various',          'Credit Card', NULL,         NULL, NULL),
('2024-12-14', 'Holiday group dinner x8',       320.00, 'Food Outside',        'Restaurant',       'Credit Card', NULL,         NULL,    NULL),
('2024-12-18', 'Streaming subscription',         18.99, 'Technology',  'Streaming Service','Credit Card', NULL,         NULL, NULL),
('2024-12-22', 'Internet bill',                  85.00, 'House',     'ISP',              'Credit Card', NULL,         NULL, 'Internet'),
('2024-12-27', 'Electricity bill',              142.80, 'House',     'Electric Co.',     'Debit Card',       NULL,         NULL, 'Electricity');


-- -----------------------------------------------------------------------
-- TRANSACTIONS
-- Income is NOT copied into this ledger: it lives in the income table and
-- counts toward monthly saving. Only income with exclude_from_monthly = TRUE
-- gets a linked deposit (created by the income trigger), so there are no
-- "Salary deposit" / "Others" rows here.
-- Using account_name_list from .env.dev:
--   Main Chequing, Home Reserve, Notice Savings,
--   TFSA Growth, TFSA Dividend, RRSP Retirement
-- Using transaction_type_database:
--   Deposit, Withdrawal, Transfer Out, Transfer In
-- Using fund_categories from .env.dev:
--   Traveling Funds, Retirement Saving, Medium-term Saving,
--   House, Emergency Funds, Others
-- -----------------------------------------------------------------------
INSERT INTO transactions (date, account_name, transaction_type, amount, fund_category, source_notes, transfer_to_account) VALUES
('2024-01-15', 'Main Chequing',    'Transfer Out',   -500.00, 'Retirement Saving',   'Monthly TFSA contribution',      'TFSA Growth'),
('2024-01-15', 'TFSA Growth',  'Transfer In',    500.00, 'Retirement Saving',   'From chequing',                  NULL),
('2024-01-15', 'Main Chequing',    'Transfer Out',   -200.00, 'House',               'House account top-up',           'Home Reserve'),
('2024-01-15', 'Home Reserve',       'Transfer In',    200.00, 'House',               'From chequing',                  NULL),
('2024-01-20', 'Main Chequing',    'Transfer Out',   -300.00, 'Retirement Saving',   'RRSP contribution',              'RRSP Retirement'),
('2024-01-20', 'RRSP Retirement',                'Transfer In',    300.00, 'Retirement Saving',   'From chequing',                  NULL),
('2024-01-31', 'TFSA Growth',  'Deposit',         120.00,'Retirement Saving',   'ETF dividend reinvested',        NULL),
('2024-02-12', 'Main Chequing',    'Transfer Out',    -500.00,'Retirement Saving',   'Monthly TFSA contribution',      'TFSA Growth'),
('2024-02-12', 'TFSA Growth',  'Transfer In',     500.00,'Retirement Saving',   'From chequing',                  NULL),
('2024-02-14', 'Main Chequing',    'Transfer Out',    -300.00,'Retirement Saving',   'RRSP contribution',              'RRSP Retirement'),
('2024-02-14', 'RRSP Retirement',                'Transfer In',     300.00,'Retirement Saving',   'From chequing',                  NULL),
('2024-02-28', 'TFSA Dividend', 'Deposit',          85.00,'Retirement Saving',   'Dividend received',              NULL),
('2024-03-11', 'Main Chequing',    'Transfer Out',    -500.00,'Retirement Saving',   'Monthly TFSA contribution',      'TFSA Dividend'),
('2024-03-11', 'TFSA Dividend', 'Transfer In',     500.00,'Retirement Saving',   'From chequing',                  NULL),
('2024-03-22', 'Home Reserve',       'Withdrawal',      -125.50,'House',               'Electricity bill',               NULL),
('2024-03-31', 'TFSA Growth',  'Deposit',         200.00,'Retirement Saving',   'ETF dividend reinvested',        NULL),
('2024-04-08', 'Main Chequing',    'Transfer Out',    -500.00,'Retirement Saving',   'Monthly TFSA contribution',      'TFSA Growth'),
('2024-04-08', 'TFSA Growth',  'Transfer In',     500.00,'Retirement Saving',   'From chequing',                  NULL),
('2024-04-14', 'Main Chequing',    'Withdrawal',      -310.00,'Traveling Funds',     'Flight - Ottawa-042024',       NULL),
('2024-04-15', 'Main Chequing',    'Withdrawal',      -280.00,'Traveling Funds',     'Hotel - Ottawa-042024',        NULL),
('2024-04-30', 'TFSA Growth',  'Deposit',         130.00,'Retirement Saving',   'ETF dividend reinvested',        NULL),
('2024-05-06', 'Main Chequing',    'Transfer Out',    -500.00,'Medium-term Saving',  'Savings top-up',                 'Notice Savings'),
('2024-05-06', 'Notice Savings',      'Transfer In',     500.00,'Medium-term Saving',  'From chequing',                  NULL),
('2024-05-31', 'TFSA Dividend', 'Deposit',          90.00,'Retirement Saving',   'Dividend received',              NULL),
('2024-06-03', 'Main Chequing',    'Transfer Out',    -600.00,'Retirement Saving',   'Monthly TFSA contribution',      'TFSA Growth'),
('2024-06-03', 'TFSA Growth',  'Transfer In',     600.00,'Retirement Saving',   'From chequing',                  NULL),
('2024-06-20', 'Main Chequing',    'Transfer Out',    -500.00,'Emergency Funds',     'Emergency fund top-up',          'Notice Savings'),
('2024-06-20', 'Notice Savings',      'Transfer In',     500.00,'Emergency Funds',     'From chequing',                  NULL),
('2024-06-28', 'TFSA Dividend', 'Deposit',         110.00,'Retirement Saving',   'Dividend received',              NULL),
('2024-07-08', 'Main Chequing',    'Transfer Out',    -600.00,'Retirement Saving',   'Monthly TFSA contribution',      'TFSA Growth'),
('2024-07-08', 'TFSA Growth',  'Transfer In',     600.00,'Retirement Saving',   'From chequing',                  NULL),
('2024-07-08', 'Main Chequing',    'Withdrawal',      -520.00,'Traveling Funds',     'Flight - Vancouver-072024',          NULL),
('2024-07-09', 'Main Chequing',    'Withdrawal',      -680.00,'Traveling Funds',     'Car rental - Vancouver-072024',      NULL),
('2024-07-31', 'TFSA Growth',  'Deposit',         135.00,'Retirement Saving',   'ETF dividend reinvested',        NULL),
('2024-08-05', 'Main Chequing',    'Transfer Out',    -600.00,'Retirement Saving',   'Monthly TFSA contribution',      'TFSA Dividend'),
('2024-08-05', 'TFSA Dividend', 'Transfer In',     600.00,'Retirement Saving',   'From chequing',                  NULL),
('2024-08-31', 'TFSA Dividend', 'Deposit',          95.00,'Retirement Saving',   'Dividend received',              NULL),
('2024-09-03', 'Main Chequing',    'Transfer Out',    -600.00,'Retirement Saving',   'Monthly TFSA contribution',      'TFSA Growth'),
('2024-09-03', 'TFSA Growth',  'Transfer In',     600.00,'Retirement Saving',   'From chequing',                  NULL),
('2024-09-03', 'Main Chequing',    'Transfer Out',    -300.00,'House',               'House account top-up',           'Home Reserve'),
('2024-09-03', 'Home Reserve',       'Transfer In',     300.00,'House',               'From chequing',                  NULL),
('2024-09-30', 'TFSA Growth',  'Deposit',         145.00,'Retirement Saving',   'ETF dividend reinvested',        NULL),
('2024-10-07', 'Main Chequing',    'Transfer Out',    -600.00,'Retirement Saving',   'Monthly TFSA contribution',      'TFSA Growth'),
('2024-10-07', 'TFSA Growth',  'Transfer In',     600.00,'Retirement Saving',   'From chequing',                  NULL),
('2024-10-14', 'Main Chequing',    'Withdrawal',      -680.00,'Traveling Funds',     'Flight - Seattle-102024',       NULL),
('2024-10-15', 'Main Chequing',    'Withdrawal',      -920.00,'Traveling Funds',     'Hotel - Seattle-102024',        NULL),
('2024-10-31', 'TFSA Dividend', 'Deposit',          88.00,'Retirement Saving',   'Dividend received',              NULL),
('2024-11-04', 'Main Chequing',    'Transfer Out',    -600.00,'Retirement Saving',   'Monthly TFSA contribution',      'TFSA Dividend'),
('2024-11-04', 'TFSA Dividend', 'Transfer In',     600.00,'Retirement Saving',   'From chequing',                  NULL),
('2024-11-20', 'Main Chequing',    'Transfer Out',   -1000.00,'Retirement Saving',   'Extra RRSP contribution',        'RRSP Retirement'),
('2024-11-20', 'RRSP Retirement',                'Transfer In',    1000.00,'Retirement Saving',   'From chequing - bonus',          NULL),
('2024-11-20', 'Main Chequing',    'Transfer Out',    -500.00,'Medium-term Saving',  'Savings top-up from bonus',      'Notice Savings'),
('2024-11-20', 'Notice Savings',      'Transfer In',     500.00,'Medium-term Saving',  'From chequing',                  NULL),
('2024-11-30', 'TFSA Growth',  'Deposit',         115.00,'Retirement Saving',   'Dividend received',              NULL),
('2024-12-02', 'Main Chequing',    'Transfer Out',    -600.00,'Retirement Saving',   'Monthly TFSA contribution',      'TFSA Growth'),
('2024-12-02', 'TFSA Growth',  'Transfer In',     600.00,'Retirement Saving',   'From chequing',                  NULL),
('2024-12-31', 'TFSA Growth',  'Deposit',         160.00,'Retirement Saving',   'ETF dividend - year end',        NULL);


-- -----------------------------------------------------------------------
-- PORTFOLIO (fake units; prices are made-up round numbers, not quotes)
-- Use "Refresh prices" on the Portfolio page to fetch live ones.
-- -----------------------------------------------------------------------
INSERT INTO portfolio_ticker_meta (ticker, display_name, currency) VALUES
('XEQT.TO', 'iShares Core Equity ETF Portfolio',     'CAD'),
('VFV.TO',  'Vanguard S&P 500 Index ETF',            'CAD'),
('ZAG.TO',  'BMO Aggregate Bond Index ETF',          'CAD'),
('VDY.TO',  'Vanguard FTSE Canadian High Dividend',  'CAD'),
('RY.TO',   'Royal Bank of Canada',                  'CAD'),
('AAPL',    'Apple Inc.',                            'USD');

INSERT INTO portfolio_holdings (ticker, asset_type, account_name, units, currency,
                                etf_category, stock_category, purpose, notes) VALUES
('XEQT.TO', 'ETF',   'TFSA Growth',     120.0000, 'CAD', 'Global',   NULL,       'Growth',   'Core all-in-one'),
('VFV.TO',  'ETF',   'TFSA Growth',      40.0000, 'CAD', 'US',       NULL,       'Growth',   NULL),
('VDY.TO',  'ETF',   'TFSA Dividend',    80.0000, 'CAD', 'Dividend', NULL,       'Dividend', NULL),
('RY.TO',   'Stock', 'TFSA Dividend',    15.0000, 'CAD', NULL,       'Finance',  'Dividend', NULL),
('ZAG.TO',  'ETF',   'RRSP Retirement', 150.0000, 'CAD', 'Bond',     NULL,       'Bond',     NULL),
('AAPL',    'Stock', 'RRSP Retirement',  10.0000, 'USD', NULL,       'Tech',     'Growth',   'USD holding');

INSERT INTO etf_prices (ticker, price_date, close) VALUES
('XEQT.TO',  '2025-12-31',  30.00),
('VFV.TO',   '2025-12-31', 140.00),
('VDY.TO',   '2025-12-31',  50.00),
('RY.TO',    '2025-12-31', 160.00),
('ZAG.TO',   '2025-12-31',  14.00),
('AAPL',     '2025-12-31', 200.00),
('USDCAD=X', '2025-12-31',   1.35);


-- -----------------------------------------------------------------------
-- RETIREMENT CONTRIBUTION ROOM (fake; the page shows the sum per account)
-- -----------------------------------------------------------------------
INSERT INTO retirement_account_limits_by_year (account_type, tax_year, annual_amount) VALUES
('TFSA', 2023,  6500.00),
('TFSA', 2024,  7000.00),
('TFSA', 2025,  7000.00),
('RRSP', 2024, 15000.00),
('RRSP', 2025, 16000.00);

INSERT INTO retirement_account_limits (account_type, total_limit) VALUES
('TFSA', 20500.00),
('RRSP', 31000.00);


-- -----------------------------------------------------------------------
-- REFERENCE LISTS (fake names; same as .env.example)
-- The migration already added the generic categories and payment methods.
-- -----------------------------------------------------------------------
INSERT INTO accounts (name, account_type, is_default_spending, sort_order) VALUES
('Main Chequing',   NULL,       TRUE,  10),
('Home Reserve',    NULL,       FALSE, 20),
('Notice Savings',  NULL,       FALSE, 30),
('TFSA Growth',     'TFSA',     FALSE, 40),
('TFSA Dividend',   'TFSA',     FALSE, 50),
('RRSP Retirement', 'RRSP',     FALSE, 60)
ON CONFLICT (name) DO NOTHING;

-- The three bank accounts are type Cash. Only for CI's old-style database
-- (built before migration 20261215233000, which allows Cash): use the old
-- types there; that migration turns them into Cash later.
DO $$
BEGIN
    UPDATE accounts SET account_type = 'Cash'
    WHERE name IN ('Main Chequing', 'Home Reserve', 'Notice Savings');
EXCEPTION WHEN check_violation THEN
    UPDATE accounts
    SET account_type = CASE WHEN name = 'Main Chequing' THEN 'Chequing' ELSE 'Savings' END
    WHERE name IN ('Main Chequing', 'Home Reserve', 'Notice Savings');
END $$;

-- Only for CI's old-style database (built from the pre-dbmate migrations,
-- before accounts.is_house_deposit was dropped): tick the house account the
-- way old prod had it, so adopting that database changes no data.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM information_schema.columns
               WHERE table_name = 'accounts' AND column_name = 'is_house_deposit') THEN
        EXECUTE 'UPDATE accounts SET is_house_deposit = (name = ''Home Reserve'')';
    END IF;
END
$$;

-- Types, %, orders and pickers are set at the end of this file (Admin > Funds).
INSERT INTO fund_categories (name, sort_order) VALUES
('Traveling Funds',    10),
('Retirement Saving',  20),
('Medium-term Saving', 30),
('House',              40),
('Emergency Funds',    50),
('Family Support',    60),
('Loans out',          62),
('Shared Trip Money',  65),
('Others',             70)
ON CONFLICT (name) DO NOTHING;

-- Cards named by bank, like a real list: three with a PDF parser and one
-- generic card with no parser (its statements go to the AI reader).
INSERT INTO payment_methods (name, statement_parser, sort_order) VALUES
('Bank_B',         'Bank_B',        10),
('Bank_C',  'Bank_C', 20),
('Bank_A',          'Bank_A',         30),
('Credit Card', NULL,         40)
ON CONFLICT (name) DO NOTHING;

-- Add anything the sample rows use that the lists above miss.
SELECT sync_reference_lists();

-- Fake store rules for the PDF upload and the store dropdown.
INSERT INTO merchant_rules (rule_type, keyword, category, sort_order) VALUES
('category',    'SUPERSTORE', 'Grocery',      10),
('category',    'COSTCO',     'Grocery',      20),
('category',    'STARBUCKS',  'Food Outside', 30),
('category',    'SHELL',      'Gas',          40),
('home_region', 'ON',         NULL,           10)
ON CONFLICT (rule_type, keyword) DO NOTHING;

INSERT INTO common_stores (name, sort_order) VALUES
('Superstore', 10),
('Costco',     20),
('Starbucks',  30),
('Shell',      40)
ON CONFLICT (name) DO NOTHING;

-- Fake mortgage: monthly payments 2024-2025, and the matching yearly split
-- and totals (principal paid 12,500 = 300,000 - 287,500).
INSERT INTO expense (date, items, amount, category, source_notes, payment_method, house_category)
SELECT d::date, 'Mortgage payment', 1300.00, 'House', 'Bank', 'Debit Card', 'Mortgage'
FROM generate_series('2024-01-01'::date, '2025-12-01'::date, interval '1 month') AS d;

UPDATE app_settings SET amount = 2000.00   WHERE key = 'biweekly_income';
UPDATE app_settings SET amount = 300000.00 WHERE key = 'mortgage_total';
UPDATE app_settings SET amount = 287500.00 WHERE key = 'mortgage_left';

INSERT INTO mortgage_yearly (year, principal, interest) VALUES
(2024, 6000.00, 9600.00),
(2025, 6500.00, 9100.00)
ON CONFLICT (year) DO NOTHING;

-- -----------------------------------------------------------------------
-- CASH FLOW EXAMPLES (2024), so the homepage chart shows every kind of flow
-- -----------------------------------------------------------------------
-- Two expenses paid from a fund ("fund withdrawal required"). The expense
-- trigger writes the linked withdrawal; they stay out of the monthly saving.
INSERT INTO expense (date, items, amount, category, source_notes, payment_method,
                     exclude_from_monthly, target_fund_category, traveling_category, trip)
VALUES
('2024-05-10', 'New laptop',         1400.00, 'Others',    'Electronics shop', 'Credit Card', TRUE, 'Medium-term Saving', NULL,     NULL),
('2024-08-02', 'Flights - Victoria-082024', 900.00, 'Traveling', 'Airline',        'Credit Card', TRUE, 'Traveling Funds',    'Flight', 'Victoria-082024');

-- Dividends are already recorded as income (source Dividend). Drop the old
-- hand-made dividend deposits so they don't show as money from people, and
-- add one capital gain cashed out straight into the retirement fund.
DELETE FROM transactions
WHERE transaction_type = 'Deposit' AND income_id IS NULL
  AND source_notes ILIKE '%dividend%';
INSERT INTO income (date, amount, source, regular, notes,
                    deposit_account, exclude_from_monthly, fund_category) VALUES
('2024-11-15', 1200.00, 'Capital Gain', FALSE, 'ETF sold, gain kept in TFSA',
 'TFSA Growth', TRUE, 'Retirement Saving');

-- Trips are always paid from the travel fund ("fund withdrawal required").
-- Mark the sample trip expenses that way; the expense trigger then writes
-- each one's linked withdrawal, replacing the older hand-made travel
-- withdrawals.
DELETE FROM transactions
WHERE fund_category = 'Traveling Funds' AND transaction_type = 'Withdrawal'
  AND expense_id IS NULL;
UPDATE expense SET exclude_from_monthly = TRUE, target_fund_category = 'Traveling Funds'
WHERE category = 'Traveling' AND exclude_from_monthly = FALSE;

-- 2025 day-to-day spending (fake), so Historical Stats has two full years
-- to compare: the same list every month, amounts varying a little by month.
INSERT INTO expense (date, items, amount, category, source_notes, payment_method)
SELECT (m + r.d * interval '1 day')::date, r.items,
       round(r.amount * (0.85 + 0.30 * ((extract(month FROM m)::int * 7 + r.d) % 10) / 10.0), 2),
       r.category, r.notes, r.card
FROM generate_series('2025-01-01'::date, '2025-12-01'::date, interval '1 month') AS g(m)
CROSS JOIN (VALUES
    ( 2, 'Weekly groceries',    260.00, 'Grocery',         'Superstore',     'Credit Card'),
    (16, 'Bulk groceries',      240.00, 'Grocery',         'Costco',         'Debit Card'),
    ( 9, 'Dinner out',          180.00, 'Food Outside',    'Thai Restaurant','Credit Card'),
    (12, 'Car insurance',       140.00, 'Car',             'Insurer',        'Debit Card'),
    (14, 'Gas',                 120.00, 'Gas',             'Shell',          'Credit Card'),
    (20, 'Phone plan',           75.00, 'Cell Phone',      'PhoneCo',        'Credit Card'),
    (22, 'Household items',      95.00, 'Household Goods', 'Online Store',   'Credit Card'),
    ( 5, 'Charity donation',     150.00, 'Donation',        'Charity',         'Debit Card'),
    (25, 'Birthday gift',        60.00, 'Gifts',           'Gift Shop',      'Credit Card'),
    (27, 'Misc',                 45.00, 'Others',          'Various',        'Cash')
) AS r(d, items, amount, category, notes, card);

-- Monthly saving split for Jan-Nov 2024 and Jan-Oct 2025, as Monthly Saving
-- Calculation writes it: the house transfer (2,150 into the house account)
-- first, then (monthly income - regular spending - house) split 15% travel,
-- 50% retirement, 25% medium-term, 10% emergency. December 2024 and Nov-Dec
-- 2025 are left unsplit on purpose.
WITH months AS (
    SELECT d::date AS m FROM generate_series('2024-01-01'::date, '2024-11-01'::date, interval '1 month') AS d
    UNION ALL
    SELECT d::date FROM generate_series('2025-01-01'::date, '2025-10-01'::date, interval '1 month') AS d
), house AS (
    INSERT INTO transactions (date, account_name, transaction_type, amount, fund_category, source_notes)
    SELECT (m + interval '1 month - 1 day')::date, 'Home Reserve', 'Deposit', 2150.00, 'House',
           'saved from ' || to_char(m, 'YYYY MM')
    FROM months
    RETURNING 1
), saving AS (
    SELECT m,
        (SELECT COALESCE(SUM(amount), 0) FROM income
          WHERE date_trunc('month', date) = m AND exclude_from_monthly = FALSE)
      - (SELECT COALESCE(SUM(amount), 0) FROM expense
          WHERE date_trunc('month', date) = m
            AND expense_counts_in_monthly_saving(exclude_from_monthly, category, house_category))
      - 2150.00 AS total
    FROM months
)
INSERT INTO transactions (date, account_name, transaction_type, amount, fund_category, source_notes)
SELECT (m + interval '1 month - 1 day')::date, 'Main Chequing', 'Deposit',
       round(total * split.pct, 2), split.fund,
       'saved from ' || to_char(m, 'YYYY MM')
FROM saving
CROSS JOIN (VALUES ('Traveling Funds', 0.15), ('Retirement Saving', 0.50),
                   ('Medium-term Saving', 0.25), ('Emergency Funds', 0.10)) AS split(fund, pct)
WHERE total > 0;

-- Travel "me vs others" comes from the fund each trip expense is withdrawn
-- from (app/utils/travel_paid_by.py): Traveling Funds = me, another fund =
-- others, no withdrawal = me.
-- 2025 trip shared with friends: they paid their share in advance into the
-- Shared Trip Money fund; the cabin is all others, the groceries are split (me 90,
-- others 150), the rest is me.
INSERT INTO transactions (date, account_name, transaction_type, amount, fund_category, source_notes) VALUES
('2025-05-20', 'Main Chequing', 'Deposit', 900.00, 'Shared Trip Money', 'Friends prepaid their share - Muskoka-062025');

INSERT INTO expense (date, items, amount, category, source_notes, payment_method,
                     traveling_category, trip, exclude_from_monthly,
                     target_fund_category, split_fund_category_1, split_amount_1) VALUES
('2025-06-12', 'Cabin rental 3 nights',   750.00, 'Traveling', 'Cabin host', 'Credit Card', 'Hotel',   'Muskoka-062025', TRUE, 'Shared Trip Money', NULL, 0.00),
('2025-06-13', 'Groceries for the cabin', 240.00, 'Traveling', 'Superstore', 'Credit Card', 'Food',    'Muskoka-062025', TRUE, 'Traveling Funds', 'Shared Trip Money', 150.00),
('2025-06-14', 'Boat tour',               160.00, 'Traveling', 'Boat tours', 'Credit Card', 'Tickets', 'Muskoka-062025', TRUE, 'Traveling Funds', NULL,     0.00),
('2025-06-15', 'Gas and parking',          85.00, 'Traveling', 'Shell',      'Credit Card', 'Rental/Gas/Parking/Tolls', 'Muskoka-062025', TRUE, 'Traveling Funds', NULL, 0.00);

-- A Christmas trip that crosses New Year, with the hotel paid six months
-- early: it belongs to December 2025 because of its name (Place-MMYYYY),
-- whatever the expense dates are.
INSERT INTO expense (date, items, amount, category, source_notes, payment_method,
                     traveling_category, trip, exclude_from_monthly, target_fund_category) VALUES
('2025-06-20', 'Hotel 5 nights (prepaid)', 820.00, 'Traveling', 'Hotel',      'Bank_B',        'Hotel',   'Montreal-122025', TRUE, 'Traveling Funds'),
('2025-12-22', 'Train to Montreal',        180.00, 'Traveling', 'Rail',       'Bank_C', 'Rental/Gas/Parking/Tolls', 'Montreal-122025', TRUE, 'Traveling Funds'),
('2025-12-28', 'Meals in Montreal',        265.00, 'Traveling', 'Various',    'Bank_C', 'Food',    'Montreal-122025', TRUE, 'Traveling Funds'),
('2026-01-02', 'Museum tickets',            60.00, 'Traveling', 'Museum',     'Bank_A',         'Tickets', 'Montreal-122025', TRUE, 'Traveling Funds'),
('2026-01-03', 'Train home',               180.00, 'Traveling', 'Rail',       'Bank_C', 'Rental/Gas/Parking/Tolls', 'Montreal-122025', TRUE, 'Traveling Funds');

-- An old-style trip row with no fund withdrawal (entered before fund links):
-- it counts as paid by me.
INSERT INTO expense (date, items, amount, category, source_notes, payment_method,
                     traveling_category, trip) VALUES
('2024-04-17', 'Taxi to airport', 45.00, 'Traveling', 'Taxi', 'Cash', 'Rental/Gas/Parking/Tolls', 'Ottawa-042024');

-- Other deposit (not income) and one fund transfer (Emergency -> Medium-term).
INSERT INTO transactions (date, account_name, transaction_type, amount, fund_category, source_notes) VALUES
('2024-07-01', 'Main Chequing', 'Deposit', 300.00, 'Family Support', 'Family support');

WITH g AS (SELECT gen_random_uuid() AS id)
INSERT INTO transactions (date, account_name, transaction_type, amount, fund_category,
                          source_notes, fund_transfer, transfer_group_id)
SELECT '2024-09-15', 'Main Chequing', t.type, t.amount, t.fund, 'Fund transfer', TRUE, g.id
FROM g CROSS JOIN (VALUES ('Withdrawal', -400.00, 'Emergency Funds'),
                          ('Deposit',     400.00, 'Medium-term Saving')) AS t(type, amount, fund);

-- -----------------------------------------------------------------------
-- RECENT MONTHS (dates follow today), so the Expense Source Checklist and the
-- "Entered so far" box have rows: 2 months ago is fully entered and split,
-- last month is half entered, this month has a few rows.
-- -----------------------------------------------------------------------
WITH m AS (SELECT date_trunc('month', current_date)::date AS this_month)
INSERT INTO income (date, amount, source, regular, notes)
SELECT (m.this_month + o * interval '1 month' + d * interval '1 day')::date,
       2000.00, 'Salary', TRUE, 'Bi-weekly pay'
FROM m CROSS JOIN (VALUES (-2), (-1)) AS months(o) CROSS JOIN (VALUES (4), (18)) AS days(d);

WITH m AS (SELECT date_trunc('month', current_date)::date AS this_month)
INSERT INTO expense (date, items, amount, category, source_notes, payment_method)
SELECT (m.this_month + r.o * interval '1 month' + r.d * interval '1 day')::date,
       r.items, r.amount, r.category, r.notes, r.card
FROM m CROSS JOIN (VALUES
    (-2,  2, 'Weekly groceries',  142.35, 'Grocery',        'Superstore',      'Credit Card'),
    (-2,  9, 'Coffee',              6.75, 'Food Outside',   'Starbucks',       'Credit Card'),
    (-2, 15, 'Gas',                58.20, 'Gas',            'Shell',           'Credit Card'),
    (-2, 21, 'Bulk groceries',    210.10, 'Grocery',        'Costco',          'Debit Card'),
    (-2, 11, 'Farmers market',     32.00, 'Grocery',        'Market stall',    'Cash'),
    (-1,  3, 'Weekly groceries',  128.90, 'Grocery',        'Superstore',      'Credit Card'),
    (-1, 12, 'Dinner out',         64.40, 'Food Outside',   'Thai Restaurant', 'Credit Card'),
    (-1, 19, 'Gas',                61.05, 'Gas',            'Shell',           'Credit Card'),
    (-1,  7, 'Bus pass',           65.00, 'Transportation', 'Transit',         'Debit Card'),
    ( 0,  0, 'Weekly groceries',   97.15, 'Grocery',        'Superstore',      'Debit Card'),
    ( 0,  0, 'Coffee',              5.95, 'Food Outside',   'Starbucks',       'Cash')
) AS r(o, d, items, amount, category, notes, card);

-- Split 2 months ago, the same way as the 2024 split above.
WITH m AS (SELECT (date_trunc('month', current_date) - interval '2 months')::date AS m),
saving AS (
    SELECT m,
        (SELECT COALESCE(SUM(amount), 0) FROM income
          WHERE date_trunc('month', date) = m AND exclude_from_monthly = FALSE)
      - (SELECT COALESCE(SUM(amount), 0) FROM expense
          WHERE date_trunc('month', date) = m
            AND expense_counts_in_monthly_saving(exclude_from_monthly, category, house_category)) AS total
    FROM m
)
INSERT INTO transactions (date, account_name, transaction_type, amount, fund_category, source_notes)
SELECT (m + interval '1 month - 1 day')::date, 'Main Chequing', 'Deposit',
       round(total * split.pct, 2), split.fund,
       'saved from ' || to_char(m, 'YYYY MM')
FROM saving
CROSS JOIN (VALUES ('Traveling Funds', 0.15), ('Retirement Saving', 0.50),
                   ('Medium-term Saving', 0.25), ('Emergency Funds', 0.10)) AS split(fund, pct)
WHERE total > 0;

-- A fund on each sample holding (Portfolio tabs split by fund).
-- (Skipped on a schema older than the column: CI's old-prod check.)
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                   WHERE table_name = 'portfolio_holdings' AND column_name = 'fund_category') THEN
        RETURN;
    END IF;
    UPDATE portfolio_holdings SET fund_category = CASE
        WHEN ticker IN ('VFV.TO', 'VDY.TO') THEN 'Medium-term Saving'
        WHEN ticker = 'RY.TO'               THEN 'Traveling Funds'
        ELSE 'Retirement Saving' END;
END
$$;

-- Asset class per sample holding, one cash holding and target % per fund
-- (Portfolio "By fund" view). Skipped on a schema older than these tables.
DO $$
BEGIN
    IF to_regclass('public.fund_asset_targets') IS NULL THEN
        RETURN;
    END IF;
    UPDATE portfolio_holdings SET asset_class = CASE ticker
        WHEN 'XEQT.TO' THEN 'Global ETF'
        WHEN 'VFV.TO'  THEN 'US ETF'
        WHEN 'VDY.TO'  THEN 'Dividend'
        WHEN 'RY.TO'   THEN 'Dividend'
        WHEN 'ZAG.TO'  THEN 'Bond ETF'
        WHEN 'AAPL'    THEN 'Growth Individual Stock' END;
    INSERT INTO portfolio_holdings (ticker, asset_type, account_name, units, currency,
                                    fund_category, asset_class, notes)
    VALUES ('CASH', 'Cash', 'Notice Savings', 2500.0000, 'CAD',
            'Medium-term Saving', 'HISA / Cash ETF', 'Sample cash holding');
    DELETE FROM fund_asset_targets;
    INSERT INTO fund_asset_targets (fund_category, asset_class, target_pct) VALUES
    ('Retirement Saving',  'Global ETF',              60.00),
    ('Retirement Saving',  'US ETF',                  15.00),
    ('Retirement Saving',  'Growth Individual Stock',  5.00),
    ('Retirement Saving',  'Bond ETF',                20.00),
    ('Medium-term Saving', 'US ETF',                  40.00),
    ('Medium-term Saving', 'Dividend',                30.00),
    ('Medium-term Saving', 'HISA / Cash ETF',         30.00),
    ('Traveling Funds',    'Dividend',                30.00),
    ('Traveling Funds',    'HISA / Cash ETF',         70.00);
END
$$;

-- Sample average book prices (one left empty = unknown).
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                   WHERE table_name = 'portfolio_holdings' AND column_name = 'avg_book_price') THEN
        RETURN;
    END IF;
    UPDATE portfolio_holdings SET avg_book_price = CASE ticker
        WHEN 'XEQT.TO' THEN 26.50
        WHEN 'VFV.TO'  THEN 120.00
        WHEN 'VDY.TO'  THEN 46.00
        WHEN 'ZAG.TO'  THEN 14.60
        WHEN 'AAPL'    THEN 150.00 END
    WHERE asset_type <> 'Cash';
END
$$;

-- Sample 52-week highs: XEQT.TO 9.1% below its high (step 1), VFV.TO
-- 17.6% below (step 3), the rest near their high.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                   WHERE table_name = 'portfolio_ticker_meta' AND column_name = 'high_52w') THEN
        RETURN;
    END IF;
    UPDATE portfolio_ticker_meta SET high_52w_as_of = '2025-12-31', high_52w_date = '2025-08-15',
        high_52w = CASE ticker
            WHEN 'XEQT.TO' THEN 33.00 WHEN 'VFV.TO' THEN 170.00 WHEN 'VDY.TO' THEN 51.00
            WHEN 'ZAG.TO' THEN 14.20 WHEN 'RY.TO' THEN 165.00 WHEN 'AAPL' THEN 210.00 END;
END
$$;

-- Sample EPS figures and 5-year median P/E (made up):
-- RY.TO forward P/E 12.3 vs normal 14 (12% below: Buy zone) but over the
-- size cap in its small fund (don't add); AAPL forward P/E 27.8 vs normal 26
-- (7% above: Wait). Watch list: MSFT (not held) forward P/E 26 vs normal 33
-- (21% below: Strong buy), XYZ (not held) EPS < 0 (don't add), ZAG.TO
-- (held) with the owner's own note.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                   WHERE table_name = 'portfolio_ticker_meta' AND column_name = 'eps_trailing') THEN
        RETURN;
    END IF;
    UPDATE portfolio_holdings SET avg_book_price = 180.00 WHERE ticker = 'RY.TO';
    INSERT INTO portfolio_ticker_meta (ticker, display_name, currency) VALUES
        ('MSFT', 'Microsoft Corp.', 'USD'), ('XYZ', 'Sample Loss Co.', 'USD')
    ON CONFLICT (ticker) DO NOTHING;
    INSERT INTO etf_prices (ticker, price_date, close) VALUES
        ('MSFT', '2025-12-31', 390.00), ('XYZ', '2025-12-31', 12.00)
    ON CONFLICT (ticker, price_date) DO NOTHING;
    UPDATE portfolio_ticker_meta SET eps_as_of = '2025-12-31', high_52w_as_of = '2025-12-31',
        eps_trailing = CASE ticker WHEN 'RY.TO' THEN 12.00 WHEN 'AAPL' THEN 6.50
                                   WHEN 'MSFT' THEN 13.00 WHEN 'XYZ' THEN -0.80 END,
        eps_forward  = CASE ticker WHEN 'RY.TO' THEN 13.00 WHEN 'AAPL' THEN 7.20
                                   WHEN 'MSFT' THEN 15.00 WHEN 'XYZ' THEN -0.40 END,
        pe_ratio     = CASE ticker WHEN 'RY.TO' THEN 13.33 WHEN 'AAPL' THEN 30.77
                                   WHEN 'MSFT' THEN 30.00 END,
        eps_growth_pct = CASE ticker WHEN 'RY.TO' THEN 8.00 WHEN 'AAPL' THEN 11.00
                                     WHEN 'MSFT' THEN 15.00 END,
        high_52w = CASE ticker WHEN 'MSFT' THEN 470.00 WHEN 'XYZ' THEN 20.00 ELSE high_52w END
    WHERE ticker IN ('RY.TO', 'AAPL', 'MSFT', 'XYZ');
    IF EXISTS (SELECT 1 FROM information_schema.columns
               WHERE table_name = 'portfolio_ticker_meta' AND column_name = 'normal_pe_5y') THEN
        UPDATE portfolio_ticker_meta SET normal_pe_5y = CASE ticker
            WHEN 'RY.TO' THEN 14.00 WHEN 'AAPL' THEN 26.00 WHEN 'MSFT' THEN 33.00 END
        WHERE ticker IN ('RY.TO', 'AAPL', 'MSFT');
        DELETE FROM watchlist;
        INSERT INTO watchlist (ticker, asset_type, fund_category, asset_class, notes) VALUES
            ('MSFT', 'Stock', 'Retirement Saving', 'Growth Individual Stock', 'Sample idea'),
            ('XYZ', 'Stock', NULL, NULL, 'Sample loss-making stock'),
            ('ZAG.TO', 'ETF', NULL, NULL, 'Held: listed only for the note');
    END IF;
END
$$;

-- Spread the sample card rows over the bank-named cards, as in a real list.
UPDATE expense
SET payment_method = (ARRAY['Bank_B', 'Bank_C', 'Bank_A', 'Credit Card'])[id % 4 + 1]
WHERE payment_method = 'Credit Card';

-- Checklist ticks: every card with rows 2 months ago, and Debit Card last month.
-- (Skipped on a schema older than the checklist table: CI's old-prod check.)
DO $$
BEGIN
    IF to_regclass('public.expense_source_checklist') IS NULL THEN
        RETURN;
    END IF;
    TRUNCATE TABLE expense_source_checklist;
    INSERT INTO expense_source_checklist (payment_method_id, month)
    SELECT DISTINCT p.id, (date_trunc('month', current_date) - interval '2 months')::date
    FROM payment_methods p
    JOIN expense e ON e.payment_method = p.name
     AND date_trunc('month', e.date) = date_trunc('month', current_date) - interval '2 months'
    UNION ALL
    SELECT p.id, (date_trunc('month', current_date) - interval '1 month')::date
    FROM payment_methods p WHERE p.name = 'Debit Card';
END
$$;

-- Fund settings (Admin > Funds). Written for every schema CI meets: the old
-- prod schema has only fund roles; since 20261213120000 funds have types,
-- %, orders and pickers; since 20261213180000 roles are gone.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM information_schema.columns
               WHERE table_name = 'fund_categories' AND column_name = 'role') THEN
        UPDATE fund_categories f SET role = r.role
        FROM (VALUES ('Traveling Funds', 'travel'), ('Retirement Saving', 'retirement'),
                     ('Medium-term Saving', 'medium_term'), ('House', 'house'),
                     ('Emergency Funds', 'emergency'), ('Family Support', 'family'))
             AS r(name, role)
        WHERE f.name = r.name AND f.role IS NULL
          AND NOT EXISTS (SELECT 1 FROM fund_categories o WHERE o.role = r.role);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                   WHERE table_name = 'fund_categories' AND column_name = 'fund_type') THEN
        RETURN;
    END IF;
    UPDATE fund_categories f
    SET fund_type = s.fund_type, adjust_order = s.adjust_order,
        display_order = s.display_order, saving_pct = s.pct,
        is_trip_fund = s.trip, is_cover_fund = s.cover
    FROM (VALUES
        ('Emergency Funds',    'emergency',  4,    10, 10, FALSE, TRUE),
        ('Traveling Funds',    'short_term', 1,    20, 15, TRUE,  FALSE),
        ('Shared Trip Money',  'short_term', NULL, 30,  0, FALSE, FALSE),
        ('Medium-term Saving', 'medium_term', 2,   40, 25, FALSE, FALSE),
        ('Retirement Saving',  'long_term',  3,    50, 50, FALSE, FALSE),
        ('Family Support',    'family',    NULL, 60,  0, FALSE, FALSE),
        ('Others',             'other',      NULL, 70,  0, FALSE, FALSE),
        ('House',              'house',      NULL, 80,  0, FALSE, FALSE),
        ('Loans out',          'loans',      NULL, 90,  0, FALSE, FALSE))
        AS s(name, fund_type, adjust_order, display_order, pct, trip, cover)
    WHERE f.name = s.name;
END
$$;

-- Ledger examples (Stage 4b): at least one row of every dbt movement_kind
-- (dbt/budget_project, fct_money_movements), so the ledger tests prove
-- something on the fake data. Fake amounts. Needs fund types, plain
-- deposits (others_money) and transfer group ids, so older schemas (CI's
-- old-prod check) skip it.
DO $$
DECLARE g uuid;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                   WHERE table_name = 'transactions' AND column_name = 'others_money')
       OR NOT EXISTS (SELECT 1 FROM information_schema.columns
                      WHERE table_name = 'fund_categories' AND column_name = 'fund_type') THEN
        RETURN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM fund_categories WHERE name = 'Loans out' AND fund_type = 'loans') THEN
        RETURN;
    END IF;

    -- Lend from savings: Medium-term -> Loans out; part repaid (moved back),
    -- the rest never repaid (plain Withdrawal from Loans out clears it).
    g := gen_random_uuid();
    INSERT INTO transactions (date, account_name, transaction_type, amount, fund_category,
                              source_notes, fund_transfer, transfer_group_id) VALUES
    ('2025-03-10', 'Main Chequing', 'Withdrawal', -500.00, 'Medium-term Saving', 'Lent to a friend', TRUE, g),
    ('2025-03-10', 'Main Chequing', 'Deposit',     500.00, 'Loans out',          'Lent to a friend', TRUE, g);
    g := gen_random_uuid();
    INSERT INTO transactions (date, account_name, transaction_type, amount, fund_category,
                              source_notes, fund_transfer, transfer_group_id) VALUES
    ('2025-06-10', 'Main Chequing', 'Withdrawal', -200.00, 'Loans out',          'Loan repaid in part', TRUE, g),
    ('2025-06-10', 'Main Chequing', 'Deposit',     200.00, 'Medium-term Saving', 'Loan repaid in part', TRUE, g);
    INSERT INTO transactions (date, account_name, transaction_type, amount, fund_category,
                              source_notes, others_money) VALUES
    ('2025-12-01', 'Main Chequing', 'Withdrawal', -300.00, 'Loans out', 'Loan never repaid', TRUE);

    -- Prepaid for a friend: expense ticked from Loans out, repaid with a
    -- plain Deposit into Loans out.
    INSERT INTO expense (date, items, amount, category, source_notes, payment_method,
                         exclude_from_monthly, target_fund_category) VALUES
    ('2025-04-05', 'Concert tickets for a friend', 120.00, 'Fun/Tickets', 'Prepaid', 'Credit Card',
     TRUE, 'Loans out');
    INSERT INTO transactions (date, account_name, transaction_type, amount, fund_category,
                              source_notes, others_money) VALUES
    ('2025-04-20', 'Main Chequing', 'Deposit', 120.00, 'Loans out', 'Friend paid me back', TRUE);

    -- Older way to record a repayment: one-time income paid into Loans out.
    INSERT INTO income (date, amount, source, regular, notes, deposit_account,
                        exclude_from_monthly, fund_category)
    VALUES ('2025-05-02', 50.00, 'Other', FALSE, 'Friend paid back lunch', 'Main Chequing',
            TRUE, 'Loans out');

    -- Big house cost from savings: Medium-term -> House, part moved back.
    g := gen_random_uuid();
    INSERT INTO transactions (date, account_name, transaction_type, amount, fund_category,
                              source_notes, fund_transfer, transfer_group_id) VALUES
    ('2025-08-12', 'Main Chequing', 'Withdrawal', -1000.00, 'Medium-term Saving', 'Roof repair', TRUE, g),
    ('2025-08-12', 'Main Chequing', 'Deposit',     1000.00, 'House',              'Roof repair', TRUE, g);
    g := gen_random_uuid();
    INSERT INTO transactions (date, account_name, transaction_type, amount, fund_category,
                              source_notes, fund_transfer, transfer_group_id) VALUES
    ('2025-09-01', 'Main Chequing', 'Withdrawal', -250.00, 'House',              'Roof repair cheaper', TRUE, g),
    ('2025-09-01', 'Main Chequing', 'Deposit',     250.00, 'Medium-term Saving', 'Roof repair cheaper', TRUE, g);

    -- Two identical old fund transfers on one day, from before group ids
    -- (matched on date, amount and account): two moves, never four.
    INSERT INTO transactions (date, account_name, transaction_type, amount, fund_category,
                              source_notes, fund_transfer) VALUES
    ('2024-11-05', 'Main Chequing', 'Withdrawal', -75.00, 'Traveling Funds', 'Old fund transfer', TRUE),
    ('2024-11-05', 'Main Chequing', 'Deposit',     75.00, 'Emergency Funds', 'Old fund transfer', TRUE),
    ('2024-11-05', 'Main Chequing', 'Withdrawal', -75.00, 'Traveling Funds', 'Old fund transfer', TRUE),
    ('2024-11-05', 'Main Chequing', 'Deposit',     75.00, 'Emergency Funds', 'Old fund transfer', TRUE);

    -- A short month: a big car repair after February 2025 was split. The
    -- saving triggers cut that month's deposits to $0 (Adjust order) and write
    -- one "saved from 2025 02 - adjustment" withdrawal of 600 from the
    -- Short-month cover fund (Emergency fund / drawdown on Historical).
    INSERT INTO expense (date, items, amount, category, source_notes, payment_method)
    SELECT '2025-02-26', 'Car repair (transmission)', SUM(amount) + 600.00, 'Car',
           'Garage', 'Credit Card'
    FROM transactions
    WHERE date >= '2025-02-01' AND date < '2025-03-01'
      AND transaction_type = 'Deposit' AND source_notes LIKE 'saved from%'
      AND fund_category <> 'House';

    -- Not my money: a damage deposit held for a tenant, then given back.
    INSERT INTO transactions (date, account_name, transaction_type, amount, fund_category,
                              source_notes, others_money) VALUES
    ('2025-02-01', 'Main Chequing', 'Deposit',     1000.00, 'Family Support', 'Damage deposit held', TRUE),
    ('2025-11-30', 'Main Chequing', 'Withdrawal', -1000.00, 'Family Support', 'Damage deposit returned', TRUE);
END
$$;

-- Income payers (Stage 2a, fake names): who paid each income. 2025 salary
-- rows already have their payer; older rows are left "(not set)" so the
-- Admin > Income payers fixing screen has something to do on dev.
DO $$
BEGIN
    IF to_regclass('public.income_payers') IS NOT NULL THEN
        -- income.payer links to this list, so clear it before emptying the list.
        UPDATE income SET payer = NULL WHERE payer IS NOT NULL;
        DELETE FROM income_payers;
        PERFORM setval(pg_get_serial_sequence('income_payers', 'id'), 1, false);
        INSERT INTO income_payers (name) VALUES
            ('Company A'), ('Blog'), ('Bank A'), ('Broker A'), ('Stock XYZ');
        UPDATE income SET payer = 'Company A'
        WHERE source = 'Salary' AND date >= DATE '2025-01-01';
    END IF;
END
$$;

-- Account cash on Investment Portfolio (migration 20261217020000): Main
-- Chequing is ticked "Cash on Portfolio", House / Loans out are not
-- investment funds (funds get their type above, after the migration ran),
-- and the cash class holds the automatic CASH rows. Skipped on older schemas.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                   WHERE table_name = 'accounts' AND column_name = 'portfolio_cash') THEN
        RETURN;
    END IF;
    UPDATE accounts SET portfolio_cash = (name = 'Main Chequing');
    UPDATE fund_categories SET is_investment_fund = fund_type NOT IN ('house', 'loans');
    UPDATE asset_classes SET portfolio_cash = FALSE WHERE name <> 'HISA / Cash ETF';
    UPDATE asset_classes SET portfolio_cash = TRUE WHERE name = 'HISA / Cash ETF';
END
$$;

-- Bank of Canada rates for AI Chat (migration 20261227010000): INVENTED values.
DO $$
BEGIN
    IF to_regclass('bank_of_canada_rates') IS NULL THEN
        RETURN;
    END IF;
    TRUNCATE TABLE bank_of_canada_rates;
    INSERT INTO bank_of_canada_rates (series, date, value) VALUES
        ('policy_rate', '2024-12-02', 3.00), ('policy_rate', '2025-12-02', 2.00),
        ('prime_rate',  '2024-12-04', 5.20), ('prime_rate',  '2025-12-03', 4.20),
        ('cpi',         '2024-11-01', 200.0), ('cpi',        '2025-11-01', 205.0),
        ('usd_cad',     '2024-12-02', 1.3000), ('usd_cad',   '2025-12-02', 1.3500);
END
$$;

COMMIT;
