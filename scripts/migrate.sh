#!/usr/bin/env sh
set -eu

if [ -z "${PSQL_DATABASE_URL:-}" ]; then
  echo "Set PSQL_DATABASE_URL, for example: postgresql://tradeai:password@localhost:5432/tradeai"
  exit 1
fi
ROOT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
for migration in "$ROOT_DIR"/backend/migrations/*.sql; do
  echo "Applying $(basename "$migration")"
  psql "$PSQL_DATABASE_URL" -v ON_ERROR_STOP=1 -f "$migration"
done
