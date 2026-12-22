---
name: new-migration
description: Create a dbmate schema migration for this app. Use when a table, column, index, constraint or database function must change.
---
1. Never edit a migration that is already merged. Create a new one:
   `./dev.sh new-migration <short_name>`.
2. Write `-- migrate:up` only. Convert rows safely: add the column (nullable
   or with a default), backfill, then enforce (NOT NULL / FK / CHECK).
3. A new list-name column gets a foreign key ON UPDATE CASCADE / ON DELETE
   RESTRICT and an entry in `NAME_COLUMNS` (app/backend/settings_backend.py).
4. Money columns are NUMERIC. Never drop dbt views by hand (dev.sh / prod.sh
   do it before migrating, then rebuild).
5. No real data: one-off prod data fixes are not migrations; describe them
   for the owner instead.
6. Test on dev: `./dev.sh migrate`, `./dev.sh migrate-status`, `./dev.sh dbt-test`.
7. The PR's "Your steps" says: `./prod.sh dump`, then `./prod.sh deploy`.
