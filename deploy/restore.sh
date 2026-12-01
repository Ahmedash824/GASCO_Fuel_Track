#!/usr/bin/env bash
# Restore a FuelTrack backup made by deploy/backup.sh. REPLACES the current data.
#
#   deploy/restore.sh 20261201T020000Z
#
# The web front end is stopped during the restore so nobody writes in the meantime.
set -euo pipefail
cd "$(dirname "$0")/.."

STAMP="${1:?usage: deploy/restore.sh <backup timestamp>}"
KEY="${FUELTRACK_BACKUP_KEY_FILE:-/etc/fueltrack/backup.key}"
SRC="${FUELTRACK_BACKUP_DIR:-/var/backups/fueltrack}"
COMPOSE="${COMPOSE:-docker compose -f docker-compose.prod.yml --env-file .env.prod}"
DB_FILE="$SRC/fueltrack-db-$STAMP.dump.enc"
UP_FILE="$SRC/fueltrack-uploads-$STAMP.tar.enc"

decrypt() { openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -pass "file:$KEY" -in "$1"; }

( cd "$SRC" && sha256sum -c "fueltrack-$STAMP.sha256" ) || { echo "checksum mismatch: not restoring" >&2; exit 1; }

echo "Stopping the web front end (no new writes)..."
$COMPOSE stop web

echo "Restoring the database..."
decrypt "$DB_FILE" | $COMPOSE exec -T db sh -c \
  'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner --single-transaction'

echo "Restoring photos..."
decrypt "$UP_FILE" | $COMPOSE exec -T api sh -c 'rm -rf /data/uploads/* && tar -C /data -xf -'

echo "Re-applying database grants..."
$COMPOSE run --rm migrate

echo "Starting the web front end..."
$COMPOSE start web
echo "restore of $STAMP complete"
