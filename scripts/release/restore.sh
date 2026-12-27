#!/usr/bin/env bash
# Restore a backup made by backup.sh.
# Usage: scripts/release/restore.sh <backup.tar.gz> [--to DIR]
# Without --to, restores into a temp directory for inspection (nothing live changes).
set -euo pipefail

backup="${1:-}"
if [ -z "$backup" ]; then
  echo "usage: $0 <backup.tar.gz> [--to DIR]" >&2
  exit 2
fi
shift

to=""
while [ "$#" -gt 0 ]; do
  case "$1" in
    --to)
      to="${2:-}"
      shift 2
      ;;
    *)
      echo "usage: $0 <backup.tar.gz> [--to DIR]" >&2
      exit 2
      ;;
  esac
done

[ -f "$backup" ] || { echo "restore.sh: backup not found: $backup" >&2; exit 1; }

if [ -z "$to" ]; then
  to="$(mktemp -d)"
  echo "Restored for inspection at $to (live files untouched)." >&2
else
  mkdir -p "$to"
fi

tar -xzf "$backup" -C "$to"
echo "$to"
