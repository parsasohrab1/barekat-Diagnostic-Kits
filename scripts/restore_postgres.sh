#!/usr/bin/env bash
set -euo pipefail

SERVICE="${POSTGRES_SERVICE:-postgres}"
: "${BACKUP_FILE:?Set BACKUP_FILE to a verified .dump file}"
if [[ "${CONFIRM_RESTORE:-}" != "YES" ]]; then
  echo "Refusing restore. Set CONFIRM_RESTORE=YES after reviewing the target." >&2
  exit 2
fi
if [[ ! -s "$BACKUP_FILE" ]]; then
  echo "Backup file is missing or empty: $BACKUP_FILE" >&2
  exit 2
fi

BACKUP_DIR="$(cd "$(dirname "$BACKUP_FILE")" && pwd)"
BASENAME="$(basename "$BACKUP_FILE")"
(
  cd "$BACKUP_DIR"
  sha256sum -c "$BASENAME.sha256"
)

SOURCE_DATABASE="$(docker compose exec -T "$SERVICE" sh -c 'printf "%s" "$POSTGRES_DB"')"
RESTORE_DATABASE="${RESTORE_DATABASE:-${SOURCE_DATABASE}_restored}"
if [[ "$RESTORE_DATABASE" == "$SOURCE_DATABASE" ]]; then
  echo "Restore target must be a separate database; refusing to overwrite the source." >&2
  exit 2
fi

docker compose exec -T "$SERVICE" sh -c \
  'createdb -U "$POSTGRES_USER" "$1"' sh "$RESTORE_DATABASE"

RESTORE_COMPLETE=0
cleanup() {
  if [[ "$RESTORE_COMPLETE" -ne 1 ]]; then
    docker compose exec -T "$SERVICE" sh -c \
      'dropdb --if-exists -U "$POSTGRES_USER" "$1"' sh "$RESTORE_DATABASE" >/dev/null 2>&1 || true
  fi
}
trap cleanup EXIT

docker compose exec -T "$SERVICE" sh -c \
  'pg_restore -U "$POSTGRES_USER" -d "$1" --no-owner --no-privileges --exit-on-error' \
  sh "$RESTORE_DATABASE" < "$BACKUP_FILE"

RESTORE_VERSION="$(docker compose exec -T "$SERVICE" sh -c \
  'psql -U "$POSTGRES_USER" -d "$1" -Atc "SELECT version_num FROM alembic_version LIMIT 1"' \
  sh "$RESTORE_DATABASE")"
if [[ -z "$RESTORE_VERSION" ]]; then
  echo "Restore completed but alembic_version could not be verified." >&2
  exit 1
fi

RESTORE_COMPLETE=1
echo "Restore verified in separate database: $RESTORE_DATABASE (Alembic $RESTORE_VERSION)"
echo "Review the restored database, then update the application connection string during a controlled cutover."
