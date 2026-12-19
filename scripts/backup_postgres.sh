#!/usr/bin/env bash
set -euo pipefail

SERVICE="${POSTGRES_SERVICE:-postgres}"
BACKUP_DIR="${BACKUP_DIR:-./backups}"
mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR"

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
BASENAME="parsel-postgres-$STAMP.dump"
BACKUP_FILE="$BACKUP_DIR/$BASENAME"
TEMP_FILE="$BACKUP_FILE.tmp"

cleanup() {
  rm -f "$TEMP_FILE"
}
trap cleanup EXIT

docker compose exec -T "$SERVICE" sh -c \
  'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom --no-owner --no-privileges' \
  > "$TEMP_FILE"

test -s "$TEMP_FILE"
mv "$TEMP_FILE" "$BACKUP_FILE"
chmod 600 "$BACKUP_FILE"

(
  cd "$BACKUP_DIR"
  sha256sum "$BASENAME" > "$BASENAME.sha256"
  chmod 600 "$BASENAME.sha256"
)

echo "PostgreSQL backup created: $BACKUP_FILE"
