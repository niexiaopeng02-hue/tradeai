#!/usr/bin/env sh
set -eu

if [ -z "${PSQL_DATABASE_URL:-}" ] || [ "$#" -ne 1 ]; then
  echo "Usage: PSQL_DATABASE_URL=postgresql://... ./scripts/restore.sh backup.dump"
  exit 1
fi
if [ ! -f "$1" ]; then
  echo "Backup file not found: $1"
  exit 1
fi
pg_restore --clean --if-exists --no-owner --dbname="$PSQL_DATABASE_URL" "$1"
echo "Restore completed from: $1"
