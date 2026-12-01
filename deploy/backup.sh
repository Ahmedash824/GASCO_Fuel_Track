#!/usr/bin/env bash
# Encrypted backup of the FuelTrack database and photo evidence (production VM).
#
#   deploy/backup.sh                 # run nightly from cron / a systemd timer (docs/RUNBOOK.md)
#
# Settings (environment):
#   FUELTRACK_BACKUP_KEY_FILE   key file for AES-256 (default /etc/fueltrack/backup.key)
#   FUELTRACK_BACKUP_DIR        destination (default /var/backups/fueltrack); copy it off the VM
#   FUELTRACK_BACKUP_KEEP_DAYS  retention (default 30)
#   COMPOSE                     compose command (default: production stack)
set -euo pipefail
cd "$(dirname "$0")/.."

KEY="${FUELTRACK_BACKUP_KEY_FILE:-/etc/fueltrack/backup.key}"
DEST="${FUELTRACK_BACKUP_DIR:-/var/backups/fueltrack}"
KEEP_DAYS="${FUELTRACK_BACKUP_KEEP_DAYS:-30}"
COMPOSE="${COMPOSE:-docker compose -f docker-compose.prod.yml --env-file .env.prod}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"

[ -r "$KEY" ] || { echo "backup key not readable: $KEY" >&2; exit 1; }
umask 077
mkdir -p "$DEST"
# A failed run must not leave files that look like a backup.
trap 'rc=$?; if [ $rc -ne 0 ]; then rm -f "$DEST"/fueltrack-*-"$STAMP".* "$DEST/fueltrack-$STAMP.sha256"; echo "backup FAILED ($rc); partial files removed" >&2; fi' EXIT
encrypt() { openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -salt -pass "file:$KEY" -out "$1"; }

# Database: pg_dump takes a consistent snapshot while the system keeps running.
$COMPOSE exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom' \
  | encrypt "$DEST/fueltrack-db-$STAMP.dump.enc"

# Photo evidence (originals and served copies).
$COMPOSE exec -T api tar -C /data -cf - uploads \
  | encrypt "$DEST/fueltrack-uploads-$STAMP.tar.enc"

( cd "$DEST" && sha256sum "fueltrack-db-$STAMP.dump.enc" "fueltrack-uploads-$STAMP.tar.enc" \
    > "fueltrack-$STAMP.sha256" )

# A backup that is empty is not a backup.
for f in "$DEST/fueltrack-db-$STAMP.dump.enc" "$DEST/fueltrack-uploads-$STAMP.tar.enc"; do
  [ "$(stat -c %s "$f")" -gt 64 ] || { echo "backup file too small: $f" >&2; exit 1; }
done

find "$DEST" -maxdepth 1 -name 'fueltrack-*' -mtime +"$KEEP_DAYS" -delete
echo "backup $STAMP written to $DEST"
