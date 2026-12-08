#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
umask 077
mkdir -p backups
backup="backups/postgres_$(date +%Y%m%d_%H%M%S).dump"
temporary="$backup.tmp"
trap 'rm -f "$temporary"' EXIT HUP INT TERM
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$temporary"
test -s "$temporary"
mv "$temporary" "$backup"
printf '%s\n' "$backup"
