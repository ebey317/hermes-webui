#!/usr/bin/env bash
# Deploy a committed tag/commit of the Master AI web app to the live user unit.
# Creates (or updates) a clean git worktree at the ref, points the service's
# WorkingDirectory at it, restarts, checks health, and rolls back on failure.
# Usage: scripts/release/deploy.sh <tag-or-commit> [worktree-dir]
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
ref="${1:-}"
worktree_dir="${2:-$HOME/master-ai-webui-release}"
unit="$HOME/.config/systemd/user/master-ai-webui.service"
service="master-ai-webui.service"

if [ -z "$ref" ]; then
  echo "usage: $0 <tag-or-commit> [worktree-dir]" >&2
  exit 2
fi
git -C "$repo_root" rev-parse --verify "$ref^{commit}" >/dev/null 2>&1 || {
  echo "deploy.sh: unknown ref: $ref" >&2
  exit 1
}
[ -f "$unit" ] || { echo "deploy.sh: unit not found: $unit" >&2; exit 1; }

if [ -d "$worktree_dir" ]; then
  if [ -n "$(git -C "$worktree_dir" status --porcelain)" ]; then
    echo "deploy.sh: worktree $worktree_dir has local changes; refusing" >&2
    exit 1
  fi
  git -C "$worktree_dir" checkout --detach "$ref"
else
  git -C "$repo_root" worktree add --detach "$worktree_dir" "$ref"
fi

backup="$unit.bak-$(date +%Y%m%d-%H%M%S)"
cp -a "$unit" "$backup"
sed -i "s|^WorkingDirectory=.*|WorkingDirectory=$worktree_dir|" "$unit"

host="$(sed -n 's/^Environment=HERMES_WEBUI_HOST=//p' "$unit" | tail -1)"
port="$(sed -n 's/^Environment=HERMES_WEBUI_PORT=//p' "$unit" | tail -1)"
base="http://${host:-127.0.0.1}:${port:-18143}"

systemctl --user daemon-reload
systemctl --user restart "$service"

ready=0
for _ in $(seq 1 45); do
  if curl -fsS --max-time 2 "$base/health" >/dev/null 2>&1; then
    ready=1
    break
  fi
  sleep 1
done

if [ "$ready" = 1 ] && curl -fsS --max-time 10 "$base/api/auth/status" >/dev/null; then
  echo "Deployed $ref at $worktree_dir"
  echo "Unit backup: $backup"
  curl -sS --max-time 10 "$base/health" | head -c 200; echo
  exit 0
fi

echo "deploy.sh: health check failed; rolling back to $backup" >&2
cp -a "$backup" "$unit"
systemctl --user daemon-reload
systemctl --user restart "$service"
for _ in $(seq 1 45); do
  if curl -fsS --max-time 2 "$base/health" >/dev/null 2>&1; then
    echo "Rolled back; service healthy." >&2
    exit 1
  fi
  sleep 1
done
echo "deploy.sh: rollback health check failed too; inspect $unit" >&2
exit 1
