#!/usr/bin/env bash
# Consistent copy of the live SQLite database (WAL included), verified, compressed, rotated.
set -euo pipefail
umask 077

DB="${ESVEX_DB:-/var/lib/esvex/esvex.db}"
DIR="${ESVEX_BACKUP_DIR:-/var/lib/esvex/backups}"
KEEP_DAYS="${ESVEX_BACKUP_KEEP_DAYS:-14}"

[ -s "$DB" ] || { echo "database not found: $DB" >&2; exit 1; }
mkdir -p "$DIR"
work="$(mktemp -d "$DIR/.work.XXXXXX")"
trap 'rm -rf "$work"' EXIT

sqlite3 "$DB" ".timeout 30000" ".backup '$work/esvex.db'"
check="$(sqlite3 "$work/esvex.db" 'PRAGMA integrity_check;')"
[ "$check" = "ok" ] || { echo "integrity check failed: $check" >&2; exit 1; }

target="$DIR/esvex-$(date -u +%Y%m%dT%H%M%SZ).db.gz"
gzip -9 "$work/esvex.db"
mv "$work/esvex.db.gz" "$target"
# Reached only after a good backup, so a broken database never rotates good copies away.
find "$DIR" -maxdepth 1 -name 'esvex-*.db.gz' -mtime "+$KEEP_DAYS" -delete
echo "backup written: $target"
