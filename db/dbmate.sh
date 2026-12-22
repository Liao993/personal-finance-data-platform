#!/bin/sh
# db/dbmate.sh — entrypoint of the `migrate` Compose service.
#
# dbmate wants one DATABASE_URL, but our .env files keep the parts separately
# (POSTGRES_USER, POSTGRES_PASSWORD, ...). This builds the URL inside the
# container, percent-encoding the user and password so special characters
# work, then runs dbmate with whatever arguments it was given:
#   docker compose run --rm migrate status
#   docker compose run --rm migrate up
# Nothing here is printed, so the password never shows in logs.
set -eu

urlencode() {
    # Percent-encode every byte (valid in URLs, and safe for any character).
    printf '%s' "$1" | od -An -tx1 -v | tr -d ' \n' | sed 's/../%&/g'
}

DATABASE_URL="postgres://$(urlencode "$POSTGRES_USER"):$(urlencode "$POSTGRES_PASSWORD")@${POSTGRES_HOST:-db}:${POSTGRES_PORT:-5432}/$(urlencode "$POSTGRES_DB")?sslmode=disable"
export DATABASE_URL

exec dbmate "$@"
