-- migrate:up
-- Card store groups (Stage 2c): which card-reward group each expense falls
-- in (Sobeys brand, Loblaws brand, Gas, Hotel, Public transit, Other
-- groceries, Dining; everything else = no group). Same answer for every row
-- of a store, so it is a rule list edited on Admin > Categories & accounts >
-- Card store groups, and dbt applies it later (Stage 6c).
--
-- 1. store_groups: the groups, in priority order (1 is checked first).
-- 2. store_group_rules: each rule belongs to one group and is exactly one of
--    a store keyword, an expense category or a travel category.
-- 3. store_key(text): lower case without spaces, apostrophes or hyphens, so
--    "Sobey's", "SOBEYS" and "sobeys" all match the keyword "sobey".
-- 4. store_group_match(items, category, travel category): the first group,
--    by priority, with a matching rule (and that rule). One place for the
--    rule, used by Admin's preview now and by dbt later.
-- Seeded with the plan's groups and keywords; category rules only for names
-- that exist in this database. Add only: no expense row changes.

CREATE TABLE IF NOT EXISTS store_groups (
    id         SERIAL       PRIMARY KEY,
    name       VARCHAR(100) NOT NULL UNIQUE,
    priority   INTEGER      NOT NULL UNIQUE CHECK (priority BETWEEN 1 AND 1000),
    is_active  BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ  NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS store_group_rules (
    id              SERIAL       PRIMARY KEY,
    group_id        INTEGER      NOT NULL REFERENCES store_groups (id) ON DELETE CASCADE,
    keyword         VARCHAR(100),
    category        VARCHAR(255),
    travel_category VARCHAR(255),
    is_active       BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT chk_store_group_rule_one_kind CHECK (
        (keyword IS NOT NULL)::int + (category IS NOT NULL)::int
        + (travel_category IS NOT NULL)::int = 1)
);
CREATE UNIQUE INDEX IF NOT EXISTS store_group_rules_unique
    ON store_group_rules (group_id, lower(coalesce(keyword, '')),
                          coalesce(category, ''), coalesce(travel_category, ''));

CREATE OR REPLACE FUNCTION store_key(p_text TEXT)
RETURNS TEXT AS $$
    SELECT lower(regexp_replace(coalesce(p_text, ''), '[[:space:]''’-]', '', 'g'));
$$ LANGUAGE sql IMMUTABLE;

CREATE OR REPLACE FUNCTION store_group_match(p_items TEXT, p_category TEXT, p_travel TEXT)
RETURNS TABLE (group_name VARCHAR, rule_id INTEGER, rule_text TEXT) AS $$
    SELECT g.name, r.id,
           CASE WHEN r.keyword IS NOT NULL THEN 'store contains "' || r.keyword || '"'
                WHEN r.category IS NOT NULL THEN 'category ' || r.category
                ELSE 'travel category ' || r.travel_category END
    FROM store_groups g
    JOIN store_group_rules r ON r.group_id = g.id
    WHERE g.is_active AND r.is_active
      AND (   (r.keyword IS NOT NULL AND store_key(r.keyword) <> ''
               AND strpos(store_key(p_items), store_key(r.keyword)) > 0)
           OR (r.category IS NOT NULL AND r.category = p_category)
           OR (r.travel_category IS NOT NULL AND r.travel_category = p_travel))
    ORDER BY g.priority, (r.keyword IS NULL), r.id
    LIMIT 1;
$$ LANGUAGE sql STABLE;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM store_groups) THEN
        INSERT INTO store_groups (name, priority) VALUES
            ('Sobeys brand', 1), ('Loblaws brand', 2), ('Gas', 3), ('Hotel', 4),
            ('Public transit', 5), ('Other groceries', 6), ('Dining', 7);

        INSERT INTO store_group_rules (group_id, keyword)
        SELECT g.id, k.keyword
        FROM (VALUES
            ('Sobeys brand', 'sobey'), ('Sobeys brand', 'foodland'),
            ('Sobeys brand', 'iga'), ('Sobeys brand', 'safeway'),
            ('Loblaws brand', 'loblaw'), ('Loblaws brand', 'nofrill'),
            ('Loblaws brand', 'no frills'), ('Loblaws brand', 'superstore'),
            ('Loblaws brand', 'independent'), ('Loblaws brand', 'citymarket'),
            ('Gas', 'esso'), ('Gas', 'shell'), ('Gas', 'husky'),
            ('Gas', 'petro canada'), ('Gas', 'petro-canada'),
            ('Hotel', 'booking.com'), ('Hotel', 'agoda'), ('Hotel', 'hotels.com'),
            ('Hotel', 'hotel')) AS k(group_name, keyword)
        JOIN store_groups g ON g.name = k.group_name;

        INSERT INTO store_group_rules (group_id, category)
        SELECT g.id, c.category
        FROM (VALUES ('Gas', 'Gas'), ('Public transit', 'Transportation'),
                     ('Other groceries', 'Grocery'), ('Dining', 'Food Outside'))
             AS c(group_name, category)
        JOIN store_groups g ON g.name = c.group_name
        WHERE EXISTS (SELECT 1 FROM expense_categories ec WHERE ec.name = c.category);

        INSERT INTO store_group_rules (group_id, travel_category)
        SELECT g.id, c.category
        FROM (VALUES ('Gas', 'Gas'), ('Hotel', 'Hotel / Stay'), ('Hotel', 'Hotel'),
                     ('Public transit', 'Public Transportation'),
                     ('Other groceries', 'Groceries'), ('Dining', 'Dining'),
                     ('Dining', 'Food'))
             AS c(group_name, category)
        JOIN store_groups g ON g.name = c.group_name
        WHERE EXISTS (SELECT 1 FROM travel_categories tc WHERE tc.name = c.category);
    END IF;
END
$$;

-- migrate:down
-- On dev: DROP FUNCTION store_group_match(TEXT, TEXT, TEXT); DROP FUNCTION
-- store_key(TEXT); DROP TABLE store_group_rules; DROP TABLE store_groups.
