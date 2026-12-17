#!/usr/bin/env bash
# Dumps Verilo's whole database (stories, readers, their accounts and choices) into BACKUP_DIR
# (default ~/backups/verilo) and keeps the newest KEEP (default 14) of each label. Nightly from cron (HOSTING.md);
# deploy.sh runs it before every update. restore.sh reads these files, and home-server's dump too.
#   hosting/backup.sh [label]
set -euo pipefail
cd "$(dirname "$0")"

dest=${BACKUP_DIR:-$HOME/backups/verilo}
keep=${KEEP:-14}
label=${1:-nightly}
mkdir -p "$dest"

if ! docker compose ps --status running --services 2>/dev/null | grep -qx db; then
  echo "Verilo's database isn't running: nothing to back up." >&2
  exit 0
fi

file="$dest/verilo-$label-$(date +%Y-%m-%d_%H%M).dump"
# pg_dump's own format (compressed); as the admin role, which can read the sign-in tables too
docker compose exec -T db pg_dump -U supabase_admin -d postgres -Fc > "$file.part"
mv "$file.part" "$file"

ls -1t "$dest"/verilo-"$label"-*.dump 2>/dev/null | tail -n +"$((keep + 1))" | xargs -r rm -f
echo "Backed up to $file ($(du -h "$file" | cut -f1))"
