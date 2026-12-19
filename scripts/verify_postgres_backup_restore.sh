#!/usr/bin/env bash
set -euo pipefail

SERVICE="${POSTGRES_SERVICE:-postgres}"
SOURCE_DATABASE="$(docker compose exec -T "$SERVICE" sh -c 'printf "%s" "$POSTGRES_DB"')"
RESTORE_DATABASE="${SOURCE_DATABASE}_restore_check_$$"
DUMP_FILE="$(mktemp)"
RESTORE_COMPLETE=0

cleanup() {
  if [[ "$RESTORE_COMPLETE" -eq 0 ]]; then
    docker compose exec -T "$SERVICE" sh -c \
      'dropdb --if-exists -U "$POSTGRES_USER" "$1"' sh "$RESTORE_DATABASE" >/dev/null 2>&1 || true
  fi
  rm -f "$DUMP_FILE"
}
trap cleanup EXIT

docker compose exec -T "$SERVICE" sh -c \
  'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom --no-owner --no-privileges' \
  > "$DUMP_FILE"
test -s "$DUMP_FILE"

docker compose exec -T "$SERVICE" sh -c \
  'createdb -U "$POSTGRES_USER" "$1"' sh "$RESTORE_DATABASE"

docker compose exec -T "$SERVICE" sh -c \
  'pg_restore -U "$POSTGRES_USER" -d "$1" --no-owner --no-privileges --exit-on-error' \
  sh "$RESTORE_DATABASE" < "$DUMP_FILE"

SOURCE_VERSION="$(docker compose exec -T "$SERVICE" sh -c \
  'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Atc "SELECT version_num FROM alembic_version LIMIT 1"')"
RESTORE_VERSION="$(docker compose exec -T "$SERVICE" sh -c \
  'psql -U "$POSTGRES_USER" -d "$1" -Atc "SELECT version_num FROM alembic_version LIMIT 1"' \
  sh "$RESTORE_DATABASE")"

SOURCE_TABLES="$(docker compose exec -T "$SERVICE" sh -c \
  'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Atc "SELECT count(*) FROM information_schema.tables WHERE table_schema = '\''public'\'' AND table_type = '\''BASE TABLE'\''"')"
RESTORE_TABLES="$(docker compose exec -T "$SERVICE" sh -c \
  'psql -U "$POSTGRES_USER" -d "$1" -Atc "SELECT count(*) FROM information_schema.tables WHERE table_schema = '\''public'\'' AND table_type = '\''BASE TABLE'\''"' \
  sh "$RESTORE_DATABASE")"

if [[ -z "$SOURCE_VERSION" || "$SOURCE_VERSION" != "$RESTORE_VERSION" ]]; then
  echo "Backup/restore Alembic version mismatch: source=$SOURCE_VERSION restore=$RESTORE_VERSION" >&2
  exit 1
fi
if [[ "$SOURCE_TABLES" != "$RESTORE_TABLES" ]]; then
  echo "Backup/restore table-count mismatch: source=$SOURCE_TABLES restore=$RESTORE_TABLES" >&2
  exit 1
fi

docker compose exec -T "$SERVICE" sh -c \
  'dropdb --if-exists -U "$POSTGRES_USER" "$1"' sh "$RESTORE_DATABASE"
RESTORE_COMPLETE=1
echo "PostgreSQL backup/restore drill passed: Alembic $SOURCE_VERSION, $SOURCE_TABLES tables."
