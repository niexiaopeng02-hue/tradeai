#!/usr/bin/env sh
set -eu

if [ -z "${PSQL_DATABASE_URL:-}" ]; then
  echo "Set PSQL_DATABASE_URL before running backup."
  exit 1
fi
BACKUP_DIR="${TRADEAI_BACKUP_DIR:-./backups}"
mkdir -p "$BACKUP_DIR"
STAMP="$(date +%Y%m%d_%H%M%S)"
TARGET="$BACKUP_DIR/tradeai_$STAMP.dump"
pg_dump --format=custom --no-owner --file="$TARGET" "$PSQL_DATABASE_URL"
echo "Backup created: $TARGET"
