#!/usr/bin/env bash
# Restore the web app unit from a backup created by deploy.sh and restart.
# Usage: scripts/release/rollback.sh <unit-backup> [service]
set -euo pipefail

backup="${1:-}"
unit="$HOME/.config/systemd/user/master-ai-webui.service"
service="${2:-master-ai-webui.service}"

if [ -z "$backup" ] || [ ! -f "$backup" ]; then
  echo "usage: $0 <unit-backup>" >&2
  exit 2
fi

cp -a "$backup" "$unit"
systemctl --user daemon-reload
systemctl --user restart "$service"
sleep 2
systemctl --user is-active "$service"
echo "Restored unit from $backup"
