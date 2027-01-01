# Runbook: running, deploying and backing up

How the owner runs this app day to day. The project overview is in
[README.md](README.md); money rules in [MONEY_RULES.md](MONEY_RULES.md); the
dbt layer in [dbt/budget_project/README.md](dbt/budget_project/README.md);
ad hoc SQL in [sql/README.md](sql/README.md).

## Try it locally with fake data

Needs Docker and git.

```bash
cp .env.example .env.dev      # fill in local passwords
./dev.sh up                   # Postgres on :5433, app on http://localhost:8502, fake seed
./dev.sh dbt                  # build the dbt views
./dev.sh dbt-test             # run every dbt test
./dev.sh dbt-docs             # dbt docs and lineage graph on http://localhost:8081
pytest -q                     # Python tests
```

## Start and stop

```bash
./dev.sh up          # start dev stack (Postgres :5433, app :8502): migrate, seed fake data if empty
./dev.sh dbt         # run dbt models
./dev.sh dbt-test    # run every dbt test on the fake seed
./dev.sh restart      # rebuild the dev database from scratch: migrations + fake seed + dbt

./prod.sh up          # start production stack (app :8501); applies pending migrations
```

### Keeping the data safe

The app has no login. What protects the data is that it runs only on this Mac:

- Every port (app, pgAdmin, dev database) listens on `127.0.0.1`, so other devices on the
  same Wi-Fi can't open it. The production database has no port at all.
  `tests/test_compose_security.py` fails if a port is ever opened wider.
- The Google Sheet key (`service/`) is mounted in production only, read-only.
- `prod.sh` makes `.env.prod` and `service/` readable by your Mac user only.
- Backups are **not encrypted by the app**. Turn on FileVault for the Mac, and encrypt the
  external drive that holds the project or the second copy. A backup folder on the Desktop
  also goes to iCloud if "Desktop & Documents Folders" is synced there.

Don't put this app on a public server as it is: it would first need a login, HTTPS, a
hosted encrypted database and its own backups.

### Database migrations (dbmate)

The schema lives in **`db/migrations/`**, one SQL file per change, applied by
[dbmate](https://github.com/amacneil/dbmate) (the `migrate` service in `docker-compose.yml`).
dbmate records each applied file in the `schema_migrations` table, so **every file runs
exactly once per database**: restarting never re-applies an old change. Dev, prod and CI
all build the database from this one folder.

```bash
./dev.sh new-migration add_budget_table   # creates db/migrations/<timestamp>_add_budget_table.sql
./dev.sh migrate                          # apply it to dev
./dev.sh migrate-status                   # applied [X] / pending [ ]
./prod.sh migrate-status                  # same, for prod (read-only)
```

Rules: never edit a file that has been merged (add a new one instead); convert existing rows
safely (add column, backfill, then enforce). The `2026120400000N_*` files are the **baseline**:
the old `database/NN_*.sql` files, unchanged apart from dbmate's `-- migrate:up` marker.
The fake dev data is `db/seed/dev_seed.sql`, loaded by `dev.sh` only, never a migration.
It refuses to run on any database that `dev.sh` has not marked as development
(`app.environment = 'development'`), so it can never empty the prod tables.

**First start of an existing database with dbmate** (`./prod.sh up` or `deploy`): there is no
`schema_migrations` table yet, so prod backs up, runs the baseline files once more (the same
thing every old `./prod.sh up` did; CI proves it changes no data) and records them. After that,
`./prod.sh up` shows "no pending migrations".

### Click-to-run menu (macOS)

Double-click **`finance_menu.command`** in Finder (or run `./finance_menu.command`). It opens
Terminal with a numbered menu: start/stop prod and dev, open the app, back up, list backups,
copy to the second drive, update, restore, automatic backups, disk space and a safe Docker
cleanup. Every item calls `prod.sh` / `dev.sh`, so their confirmations and safety checks
still apply. The first time, macOS may ask you to confirm opening it.

### Production: deploy, backup and restore

```bash
./prod.sh dump                          # back up now (also: ./prod.sh backup)
./prod.sh backups                       # list backup sets
./prod.sh deploy                        # backup -> pull main -> build -> migrate -> start -> dbt run
./prod.sh restore                       # replace the WHOLE database from the latest backup
./prod.sh restore 2026-12-04_090000     # ... or from a named backup set
./prod.sh restore latest --tables "etf_prices"   # replace only some tables
./prod.sh restore latest --tables "expense" --no-dbt
```

Backups are stored **outside the project folder**, in `BACKUP_DIR` (set it in `.env.prod`;
default `~/personal_finance_backups`). `prod.sh` refuses a folder inside the repo. Each run
makes one timestamped folder:

| File | Used for |
|------|----------|
| `full.dump` | whole database (schema + all tables, `pg_dump -Fc`): disaster recovery, new computer |
| `<table>.sql.gz` | data of one app table: restore a single table (`--tables`) |
| `manifest.txt`, `SHA256SUMS` | what was saved, from which commit; checked before every restore |

Optional second copy: set `BACKUP_COPY_DIR` in `.env.prod` (e.g. a folder on an external
SSD). Every backup is then also copied there and checksum-verified. If that drive is not
plugged in, the copy is skipped with a warning; `./prod.sh backup-copy` copies the latest
backup later.

`latest` points at the newest manual, scheduled or pre-deploy backup. Scheduled sets are
removed after 30 days (`BACKUP_KEEP_DAYS`), all others after 365 days
(`BACKUP_KEEP_DAYS_MANUAL`), and the newest 5 are always kept (`BACKUP_KEEP_MIN`).
Folders made by the older standalone `backup.sh` still restore (table by table).

Safety rules built in:

- `deploy` refuses to run with uncommitted changes and always backs up first.
- `restore` asks you to type `restore`, takes a `pre-restore` safety backup, stops the app,
  and loads everything in **one transaction**: if anything fails, nothing changes.
- A table restore turns off the tables' triggers while loading (the backup already holds their
  results) and always restores `income`, `expense` and `transactions` together.

### Automatic backups (macOS)

```bash
./prod.sh schedule daily          # every day at 21:00 (or: daily 07:30, weekly, weekly 20:00)
./prod.sh schedule test           # run it once now and show the log
./prod.sh schedule status         # installed? last runs
./prod.sh schedule off            # remove it (backups stay)
```

This installs a launchd job (`~/Library/LaunchAgents/local.personal-finance.backup.plist`).
If the Mac is asleep at that time, it runs when the Mac wakes. Each run:

- skips when Docker or the prod database is not running (it never starts prod itself);
- saves nothing when the data is identical to the latest backup;
- shows a macOS notification if the backup fails.

Log: `~/Library/Logs/personal_finance_backup.log`. macOS may block background jobs from the
Desktop, Documents or an external disk; `schedule test` tells you if that happens. The simplest
fix is a `BACKUP_DIR` outside those folders, such as `~/personal_finance_backups`.

Keep a second copy of `BACKUP_DIR` on another disk or an encrypted cloud folder: one copy on
the same computer does not survive a lost or broken machine.

### Daily prices and "what to buy" e-mail (macOS)

```bash
./prod.sh report-email setup        # once: Gmail address + app password into macOS Keychain
./prod.sh report-email test         # send one e-mail now (checks the setup)
./prod.sh schedule-prices daily     # Mon-Fri at 18:00 (or: daily 17:30)
./prod.sh schedule-prices test      # run it once now and show the log
./prod.sh schedule-prices status    # installed? e-mail set up? last runs
./prod.sh schedule-prices off       # stop the daily job (Keychain item stays)
./prod.sh report-email off          # delete the Keychain item
```

Each weekday run fetches prices, 52-week highs, EPS and the 5-year P/E for your holdings and
your watch list (same as 🔄 Fetch Live Prices) and
builds the same signals as the Investment Portfolio page (📬 Today's report). On a day with a
buy signal it e-mails you the report, from your Gmail address to itself; no signal = no e-mail.
Like the backup job it skips when Docker or the prod app is not running, and never starts prod.

E-mail security:

- Gmail needs **2-Step Verification** and an **app password**
  (https://myaccount.google.com/apppasswords). Never use your normal Google password.
- `report-email setup` lets macOS `security` prompt for the app password and stores it only
  in your login Keychain (item `personal-finance-report-email`). It is not in `.env.prod`, the
  repo, Docker or a log. At send time it is piped straight from Keychain to the job on stdin.
- The e-mail has tickers, buy %, market prices, buy-below prices and % points vs target
  only: no holding values, units, prices paid, balances or account names.
- To stop: `./prod.sh report-email off` and revoke the app password in your Google account.

Log: `~/Library/Logs/personal_finance_prices.log`.

### Monthly savings e-mail with a locked PDF (macOS)

Your Current Saving Status balances (total, by account, by fund) on your phone, once a month.
It uses the Gmail address and app password from `report-email setup` above.

```bash
./prod.sh savings-email setup            # once: choose the password that opens the PDF
./prod.sh savings-email send             # send one now (any time, e.g. after moving money)
./prod.sh savings-email schedule         # monthly from day 1 at 09:00 (or: schedule 5 08:30)
./prod.sh savings-email status           # set up? scheduled? last month sent
./prod.sh savings-email unschedule       # stop the monthly e-mail (password stays)
./prod.sh savings-email off              # stop it and delete the PDF password
```

The job looks every day at the set time and sends once per month, so if the Mac, Docker or the
app is off on day 1, the report goes out on the next day they are running. `send` counts as
that month's report. It never starts prod.

Security:

- Amounts, fund and account names are **only inside the PDF**, encrypted with AES-256. The
  subject, text and file name of the e-mail hold nothing private.
- The PDF password is only in your login Keychain (item `personal-finance-savings-pdf`), piped
  to the job on stdin: not in `.env.prod`, the repo, a command line or a log. No password, or
  any error = nothing is sent. The PDF is built in memory, never saved on the Mac.
- Someone who gets into your mailbox can try passwords on the PDF for as long as they like, so
  use a long one (12 characters is the minimum; 4 or 5 random words is good), not your Gmail
  password, and keep it in your phone's password manager.
- After opening it on your phone, don't save or share an unlocked copy.
- A new password (run `setup` again) works for new PDFs only; old ones keep the old password.

Log (no amounts in it): `~/Library/Logs/personal_finance_savings_email.log`.

### Setting up on a new computer

1. Install Docker Desktop and git, start Docker, then `git clone` this repo and `cd` into it.
2. Copy your newest backup folder (e.g. `2026-12-04_210000` from your SSD) to the new computer.
3. Run one command, giving it that folder:

   ```bash
   ./prod.sh setup /path/to/2026-12-04_210000
   ```

   The first run creates `.env.prod` from `.env.example` and stops: fill in a new
   `POSTGRES_PASSWORD`, `BACKUP_DIR` (outside the project) and, optionally, `BACKUP_COPY_DIR`,
   keep them in a password manager, then run the same command again. It then checks Docker and
   the backup, builds, starts the database, applies the migrations, restores the backup (type
   `restore` to confirm), starts the app, runs dbt and makes the first backup on this computer.
   It refuses to run when prod on this computer already has data (use `./prod.sh restore` then).
4. Open http://localhost:8501, then turn on automatic backups: `./prod.sh schedule daily`.

Your accounts, funds, categories, stores and payment methods are stored in the database, so
they come back with the backup. `.env.prod` holds only passwords and machine settings.

pgAdmin 4 is also included for ad hoc SQL analysis:

- Development: http://localhost:5050
- Production: http://localhost:5051
- Default local login: `admin@example.com` / `change-me-before-use`

Set `PGADMIN_DEFAULT_EMAIL` and `PGADMIN_DEFAULT_PASSWORD` in the ignored `.env.dev` and `.env.prod` files before using it. Connect as the **read-only user** `budget_readonly` (password `READONLY_DB_PASSWORD` in the env file; host `db`, port `5432`): it can read every table and view but never change data. Saved queries live in [`sql/queries/`](sql/queries/). Step-by-step: [sql/README.md](sql/README.md). Change data on the Admin page; one-off fixes go through `./prod.sh run-sql FILE` (backs up first).

Requires Docker and a `.env.dev` / `.env.prod` file with database passwords and machine settings (copy `.env.example`). AI Chat also needs the local AI below; Ollama is no longer used.

### Local AI (statements and AI Chat)

Upload Expense reads every card with the same rules and compares the rows with the totals
printed on the statement. A small AI model reads only the lines the rules cannot place, so
most statements never use it. AI Chat uses a second small model to work out which number
you ask about, and a very small third one to find the right explanation. Install all three once per computer (6 GB on disk; one is loaded at a time, up to
4.5 GB of memory; give Docker Desktop at least 6 GB in Settings > Resources):

```bash
./prod.sh get-ai-model
```

This puts Qwen2.5-1.5B (statements), Qwen3-1.7B (chat numbers) and bge-small (chat
explanations, 67 MB) into `./models`; files that are already there are not downloaded again. Models downloaded
before 25 December 2026 are in an older file format the app no longer reads, so run it once more
after that deploy. The old `*.safetensors` files can then be deleted. Without the models Upload
Expense still works (unclear lines are listed for you to add by hand); AI Chat does not.

**Where statements go: nowhere.** The PDF is opened in the memory of the app on this
computer. `get-ai-model` is the only step that uses the internet, and it only downloads. The
app runs the model with the llama.cpp library inside its own container, runs no code
from the model's publisher, and writes no statement text to logs. To see for yourself, turn
Wi-Fi off and upload a statement.

#### AI Chat: check it and teach it

```bash
./prod.sh chat-check
./dev.sh chat-score
```

`chat-check` compares every chat number with its page and checks that every worked example
adds up (read-only, prints no amounts). `chat-score` asks invented questions and counts the
right answers.

- **Wrong amount for the right number**: run `chat-check`, then fix the metric in
  `dbt/budget_project/models/semantic/semantic_layer.yml`.
- **Wrong number for the question**: open "How was this worked out?" under the answer, then
  "Teach the chat", copy the lines into `app/modules/money_chat/examples.yml`, correct `metric` / `show`, and replace real
  names. Add a *different* wording to `test_questions.yml` and run `chat-score`.
- **Wrong or missing explanation**: edit the card in
  `app/modules/money_chat/knowledge/*.yml` (its `answer`, or add your wording to `ask`), then
  run `chat-score`. A rule that changes in `MONEY_RULES.md` changes on its card too.
- **Your own explanation or investment idea**: AI Chat, **Questions, notes, ratings**, **My notes**. No code,
  no restart. It stays in your database.
- **What to improve first**: rate answers with the thumbs; **Questions, notes, ratings** > **Ratings** lists
  the questions that went wrong.

The page keeps five conversations and never deletes one by itself.

Interest rate, inflation and US dollar questions use public Bank of Canada figures. The daily
price job (`schedule-prices`) refreshes them; to download them by hand:

```bash
./prod.sh get-market-data
```

The request names four public series and a start date, nothing about you. Without it, the chat
says the figures are not downloaded yet; everything else works.
