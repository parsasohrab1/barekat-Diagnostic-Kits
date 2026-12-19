#!/usr/bin/env bash
set -euo pipefail

SERVICE="${POSTGRES_SERVICE:-postgres}"
EXISTING_ID="99999999-9999-4999-8999-999999999991"
NEW_ID="99999999-9999-4999-8999-999999999992"
EXISTING_EMAIL="migration-009-existing@example.invalid"
NEW_EMAIL="migration-009-new@example.invalid"

run_sql() {
  docker compose exec -T "$SERVICE" sh -c \
    'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -c "$1"' sh "$1"
}

run_query() {
  docker compose exec -T "$SERVICE" sh -c \
    'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Atc "$1"' sh "$1"
}

cleanup() {
  run_sql "DELETE FROM users WHERE email IN ('$EXISTING_EMAIL', '$NEW_EMAIL')" >/dev/null 2>&1 || true
  docker compose run --rm --no-deps migrate alembic upgrade head >/dev/null 2>&1 || true
  docker compose start api worker >/dev/null 2>&1 || true
}
trap cleanup EXIT

docker compose stop api worker
docker compose run --rm --no-deps migrate alembic downgrade 008

run_sql "INSERT INTO users (id,email,hashed_password,full_name,role,is_active,created_at,tenant_id,center_id,is_platform_admin) VALUES ('$EXISTING_ID','$EXISTING_EMAIL','not-a-real-hash','Migration Existing','operator',TRUE,NOW(),NULL,NULL,FALSE)"

docker compose run --rm --no-deps migrate alembic upgrade 009

EXISTING_FLAG="$(run_query "SELECT password_reset_required FROM users WHERE email='$EXISTING_EMAIL'")"
if [[ "$EXISTING_FLAG" != "t" ]]; then
  echo "Existing accounts must be marked for password rotation; got '$EXISTING_FLAG'." >&2
  exit 1
fi

run_sql "INSERT INTO users (id,email,hashed_password,full_name,role,is_active,created_at,tenant_id,center_id,is_platform_admin) VALUES ('$NEW_ID','$NEW_EMAIL','not-a-real-hash','Migration New','operator',TRUE,NOW(),NULL,NULL,FALSE)"
NEW_FLAG="$(run_query "SELECT password_reset_required FROM users WHERE email='$NEW_EMAIL'")"
if [[ "$NEW_FLAG" != "f" ]]; then
  echo "New accounts must default to no forced rotation; got '$NEW_FLAG'." >&2
  exit 1
fi

run_sql "DELETE FROM users WHERE email IN ('$EXISTING_EMAIL', '$NEW_EMAIL')"
docker compose run --rm --no-deps migrate alembic downgrade 008
docker compose run --rm --no-deps migrate alembic upgrade head

FINAL_REVISION="$(run_query "SELECT version_num FROM alembic_version LIMIT 1")"
if [[ "$FINAL_REVISION" != "009" ]]; then
  echo "Migration chain did not return to head 009; got '$FINAL_REVISION'." >&2
  exit 1
fi

echo "Password-rotation migration passed: existing users=true, new users=false, rollback/upgrade=head 009."
