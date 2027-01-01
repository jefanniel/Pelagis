#!/bin/sh
# Nightly database backup for the production VM (docs/deploy.md, "Data").
#
#   0 2 * * * /srv/pelagis/scripts/backup.sh >> /srv/pelagis/backups/backup.log 2>&1
#
# Writes backups/pelagis-YYYY-MM-DD.dump (pg_dump custom format) and deletes
# dumps older than PELAGIS_BACKUP_KEEP_DAYS (14). It creates the directory
# itself, and keeps a dump only when pg_dump produced a real archive: anything
# else exits non-zero with nothing left behind that looks like a backup.
#
# COMPOSE and PELAGIS_BACKUP_DIR override the compose command and the directory.
set -eu

cd "$(dirname "$0")/.."
COMPOSE="${COMPOSE:-docker compose -f docker-compose.yml -f docker-compose.prod.yml}"
DIR="${PELAGIS_BACKUP_DIR:-backups}"
KEEP_DAYS="${PELAGIS_BACKUP_KEEP_DAYS:-14}"

mkdir -p "$DIR"
out="$DIR/pelagis-$(date +%F).dump"
partial="$out.partial"
trap 'rm -f "$partial"' EXIT

if ! $COMPOSE exec -T db pg_dump -U pelagis -Fc pelagis > "$partial"; then
  echo "backup: pg_dump failed" >&2
  exit 1
fi
# A custom-format archive starts with PGDMP; empty output or an error message does not.
if [ "$(head -c 5 "$partial")" != "PGDMP" ]; then
  echo "backup: pg_dump wrote no archive" >&2
  exit 1
fi
mv "$partial" "$out"
find "$DIR" -name 'pelagis-*.dump' -mtime +"$KEEP_DAYS" -delete
echo "backup: wrote $out ($(wc -c < "$out" | tr -d ' ') bytes)"
