-- migrate:up
-- Traveling expenses never count as regular spending.
--
-- The owner's rule: Monthly Saving Calculation leaves out every expense in
-- the Traveling category, whether or not 'fund withdrawal required' is
-- ticked (older trips were recorded before that tick existed; their money
-- left Traveling Funds as separate withdrawals). The travel auto-adjust
-- triggers use this function, so they follow the same rule: changing a
-- Traveling expense no longer moves a month's travel saving.
--
-- Only the function changes; no rows are changed.
CREATE OR REPLACE FUNCTION expense_counts_in_monthly_saving(
    p_exclude BOOLEAN, p_category TEXT, p_house_category TEXT
)
RETURNS BOOLEAN AS $$
    SELECT COALESCE(
        p_exclude = FALSE
        AND p_category <> 'House'
        AND p_category <> 'Traveling'
        AND p_house_category IS NULL,
        FALSE
    );
$$ LANGUAGE sql IMMUTABLE;

-- migrate:down
CREATE OR REPLACE FUNCTION expense_counts_in_monthly_saving(
    p_exclude BOOLEAN, p_category TEXT, p_house_category TEXT
)
RETURNS BOOLEAN AS $$
    SELECT COALESCE(
        p_exclude = FALSE
        AND p_category <> 'House'
        AND p_house_category IS NULL,
        FALSE
    );
$$ LANGUAGE sql IMMUTABLE;
