#!/usr/bin/env bash
set -euo pipefail
umask 077
backup_dir=/var/backups/glucotwin
install -d -m 700 "$backup_dir"
backup_file="$backup_dir/glucotwin-$(date -u +%Y%m%dT%H%M%SZ).dump"
trap 'rm -f "${backup_file}.partial"' EXIT
cd /opt/glucotwin/deploy
docker compose exec -T postgres pg_dump -U glucotwin -d glucotwin --format=custom --no-owner --no-acl > "${backup_file}.partial"
mv "${backup_file}.partial" "$backup_file"
find "$backup_dir" -maxdepth 1 -type f -name 'glucotwin-*.dump' -mtime +14 -delete
printf 'Database backup completed: %s\n' "$backup_file"
