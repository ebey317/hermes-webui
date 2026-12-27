#!/usr/bin/env bash
# Back up the Master AI web app's live state, config, and systemd user unit.
# Usage: scripts/release/backup.sh [DEST_DIR]
set -euo pipefail

dest_dir="${1:-$HOME/backups/master-ai-webui}"
stamp="$(date +%Y%m%d-%H%M%S)"
mkdir -p -m 700 "$dest_dir"
out="$dest_dir/master-ai-webui-$stamp.tar.gz"
umask 077

paths=()
if [ -d "$HOME/.master-ai-webui" ]; then
  paths+=(".master-ai-webui")
fi
if [ -f "$HOME/.config/systemd/user/master-ai-webui.service" ]; then
  paths+=(".config/systemd/user/master-ai-webui.service")
fi
if [ "${#paths[@]}" -eq 0 ]; then
  echo "backup.sh: nothing to back up under $HOME" >&2
  exit 1
fi

tar -czf "$out" -C "$HOME" "${paths[@]}"
chmod 600 "$out"
echo "$out"
