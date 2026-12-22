-- migrate:up
-- Rules the PDF statement upload uses, and the store pick-list of the expense
-- forms. They used to be lists in app/utils/data.py.
--
-- merchant_rules (matched against the statement description, upper case,
-- spaces removed for 'category'; first match by sort_order wins):
--   category     keyword -> expense category (e.g. a grocery chain -> Grocery)
--   hotel        keyword marks a travel expense as Hotel
--   not_travel   keyword of a local bill that can show another region's code
--   home_region  region code at the end of a description that means "home";
--                any other code means Traveling. No home region = no travel
--                detection.
-- common_stores: names offered in the "Items" store dropdown.
--
-- Only the generic booking sites are added here. Personal store names and the
-- home region are loaded by the owner (./prod.sh run-sql <file>), never
-- committed. Existing expense rows are not changed.

CREATE TABLE IF NOT EXISTS merchant_rules (
    id         SERIAL       PRIMARY KEY,
    rule_type  VARCHAR(20)  NOT NULL,
    keyword    VARCHAR(100) NOT NULL,
    category   VARCHAR(255),
    sort_order INTEGER      NOT NULL DEFAULT 1000,
    is_active  BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT uq_merchant_rule UNIQUE (rule_type, keyword),
    CONSTRAINT chk_merchant_rule_type
        CHECK (rule_type IN ('category', 'hotel', 'not_travel', 'home_region')),
    CONSTRAINT chk_merchant_rule_category
        CHECK ((rule_type = 'category') = (category IS NOT NULL))
);

CREATE TABLE IF NOT EXISTS common_stores (
    id         SERIAL       PRIMARY KEY,
    name       VARCHAR(255) NOT NULL UNIQUE,
    sort_order INTEGER      NOT NULL DEFAULT 1000,
    is_active  BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ  NOT NULL DEFAULT now()
);

INSERT INTO merchant_rules (rule_type, keyword, sort_order) VALUES
    ('hotel', 'AGODA',   10),
    ('hotel', 'BOOKING', 20),
    ('hotel', 'EXPEDIA', 30),
    ('hotel', 'AIRBNB',  40)
ON CONFLICT (rule_type, keyword) DO NOTHING;

-- migrate:down
-- No automatic undo. Restore a backup instead.
