#!/bin/sh
# Nightly backup on the VM host (NFR-4): a custom-format database dump and an
# archive of the uploaded proofs, kept for 7 days. Copy them off the VM as well.
# The dump holds the token-signing key, officer password hashes and personal data:
# set BACKUP_AGE_RECIPIENT to the owner's age public key to encrypt both files.
# Run from cron as the deployment user, for example:
#   30 3 * * * BACKUP_AGE_RECIPIENT=age1... sh /opt/sewasetu/infrastructure/backup.sh >> "$HOME/sewasetu-backup.log" 2>&1
set -eu
umask 077

cd "$(dirname "$0")/.."
BACKUP_DIR="${BACKUP_DIR:-/var/backups/sewasetu}"
stamp="$(date +%Y%m%d-%H%M%S)"
db_file="$BACKUP_DIR/db-$stamp.dump"
uploads_file="$BACKUP_DIR/uploads-$stamp.tar.gz"
mkdir -p "$BACKUP_DIR"
# A failed run leaves no partial file that could be mistaken for a backup.
trap 'rm -f "$db_file.partial" "$db_file.partial.age" "$uploads_file.partial" "$uploads_file.partial.age"' EXIT

# finish <partial file> <final name>: encrypt when a recipient is set, then publish.
finish() {
    if [ -n "${BACKUP_AGE_RECIPIENT:-}" ]; then
        age -r "$BACKUP_AGE_RECIPIENT" -o "$1.age" "$1"
        rm -f "$1"
        mv "$1.age" "$2.age"
    else
        mv "$1" "$2"
    fi
}

docker compose -f infrastructure/compose.yaml -f infrastructure/compose.https.yaml exec -T db \
    sh -c 'pg_dump -Fc -U "$POSTGRES_USER" -d "$POSTGRES_DB"' > "$db_file.partial"
finish "$db_file.partial" "$db_file"

docker compose -f infrastructure/compose.yaml -f infrastructure/compose.https.yaml exec -T app \
    tar -C /var/sewasetu -czf - uploads > "$uploads_file.partial"
finish "$uploads_file.partial" "$uploads_file"

# Keep 7 days: only this script's own files, only in the backup directory.
find "$BACKUP_DIR" -maxdepth 1 -type f \( -name 'db-*.dump' -o -name 'db-*.dump.age' -o -name 'uploads-*.tar.gz' -o -name 'uploads-*.tar.gz.age' \) -mtime +6 -delete
echo "backup completed $stamp"
