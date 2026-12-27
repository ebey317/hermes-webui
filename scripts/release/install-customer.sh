#!/usr/bin/env bash
# Master AI web app — customer installer (Linux / macOS / WSL).
#
# Installs the tagged web app into ~/master-ai-webui for the current user,
# creates its venv, asks the customer for a password locally (never echoed),
# binds loopback only (127.0.0.1) and starts it as a systemd user service
# (Linux/WSL) or a background process (macOS / MASTER_AI_WEBUI_NO_SYSTEMD=1).
#
# Master AI (Sensei on 8080) must already be installed with its install.sh;
# the web app's chat backend is Sensei.
set -euo pipefail

REF="${MASTER_AI_WEBUI_REF:-master-ai-webui-v0.2.1}"
REPO="${MASTER_AI_WEBUI_REPO:-https://github.com/ebey317/hermes-webui.git}"
INSTALL_DIR="${MASTER_AI_WEBUI_DIR:-$HOME/master-ai-webui}"
PORT="${HERMES_WEBUI_PORT:-18143}"
HOST="127.0.0.1"
ENV_DIR="$HOME/.master-ai-webui"
ENV_FILE="$ENV_DIR/webui.env"
UNIT_DIR="$HOME/.config/systemd/user"
UNIT="$UNIT_DIR/master-ai-webui.service"
SERVICE="master-ai-webui.service"
NO_SYSTEMD="${MASTER_AI_WEBUI_NO_SYSTEMD:-0}"

if [ "${1:-}" = "--help" ] || [ "${1:-}" = "-h" ]; then
  cat <<EOF
Usage: bash scripts/release/install-customer.sh

Installs the Master AI web app tag $REF into $INSTALL_DIR for this user.
- asks for a web app password locally (never printed)
- binds $HOST:$PORT only (no public or Tailscale exposure)
- installs a systemd user service on Linux/WSL; otherwise starts a background
  process and writes $INSTALL_DIR/webui.pid

Prerequisites: Master AI's install.sh (Sensei on 8080), python3 3.11-3.13, git, curl.
Environment overrides: MASTER_AI_WEBUI_REF, MASTER_AI_WEBUI_DIR, HERMES_WEBUI_PORT,
MASTER_AI_WEBUI_NO_SYSTEMD=1.
EOF
  exit 0
fi

say() { printf '%s\n' "$*"; }
die() { printf 'install-customer.sh: %s\n' "$*" >&2; exit 1; }

command -v git >/dev/null 2>&1 || die "git is required"
command -v curl >/dev/null 2>&1 || die "curl is required"
PYTHON=""
for candidate in python3.13 python3.12 python3.11 python3; do
  if command -v "$candidate" >/dev/null 2>&1 && "$candidate" - <<'PY' >/dev/null 2>&1
import sys
raise SystemExit(0 if (3, 11) <= sys.version_info[:2] <= (3, 13) else 1)
PY
  then
    PYTHON="$candidate"
    break
  fi
done
[ -n "$PYTHON" ] || die "python3 3.11-3.13 is required (install python3.12 or python3.13)"

# Master AI's installer provides Sensei (the web app's chat backend) on 8080.
if [ ! -e "$HOME/scripts/master_ai.py" ] && ! systemctl --user list-unit-files 2>/dev/null | grep -q '^master-ai-ui.service'; then
  die "Master AI is not installed yet. Run Master AI's install.sh first (it installs Sensei on 8080), then rerun this installer."
fi

if [ -f "$INSTALL_DIR/server.py" ]; then
  say "Using existing checkout at $INSTALL_DIR"
else
  say "Cloning $REPO at $REF into $INSTALL_DIR ..."
  mkdir -p "$(dirname "$INSTALL_DIR")"
  git clone --depth 1 --branch "$REF" "$REPO" "$INSTALL_DIR"
fi

if [ ! -x "$INSTALL_DIR/.venv/bin/python" ]; then
  say "Creating Python virtualenv ($PYTHON) ..."
  "$PYTHON" -m venv "$INSTALL_DIR/.venv"
fi
"$INSTALL_DIR/.venv/bin/python" -m pip install --quiet --upgrade pip
"$INSTALL_DIR/.venv/bin/python" -m pip install --quiet -r "$INSTALL_DIR/requirements.txt"
say "Dependencies installed."

# Password: the customer chooses it here; it is never echoed or logged.
PW=""
PW2=""
while true; do
  read -rsp "Choose a password for the web app (at least 8 characters): " PW
  echo
  if [ "${#PW}" -lt 8 ]; then
    say "Too short; try again."
    continue
  fi
  read -rsp "Confirm password: " PW2
  echo
  if [ "$PW" = "$PW2" ]; then
    break
  fi
  say "Passwords did not match; try again."
done
mkdir -p -m 700 "$ENV_DIR"
umask 077
printf 'HERMES_WEBUI_PASSWORD=%s\n' "$PW" > "$ENV_FILE"
chmod 600 "$ENV_FILE"
unset PW PW2
say "Password saved to $ENV_FILE (mode 600)."

started_with_systemd=0
if [ "$NO_SYSTEMD" != "1" ] && command -v systemctl >/dev/null 2>&1 \
  && systemctl --user show-environment >/dev/null 2>&1; then
  mkdir -p "$UNIT_DIR"
  if [ -f "$UNIT" ]; then
    cp -a "$UNIT" "$UNIT.bak-$(date +%Y%m%d-%H%M%S)"
  fi
  cat > "$UNIT" <<EOF
[Unit]
Description=Master AI web app
After=network-online.target

[Service]
WorkingDirectory=$INSTALL_DIR
Environment=MASTER_AI_CHAT_BACKEND=sensei
Environment=HERMES_WEBUI_HOST=$HOST
Environment=HERMES_WEBUI_PORT=$PORT
EnvironmentFile=$ENV_FILE
ExecStart=$INSTALL_DIR/.venv/bin/python server.py
Restart=on-failure
RestartSec=10

[Install]
WantedBy=default.target
EOF
  systemctl --user daemon-reload
  systemctl --user enable --now "$SERVICE"
  started_with_systemd=1
else
  ( cd "$INSTALL_DIR" && nohup env MASTER_AI_CHAT_BACKEND=sensei \
      HERMES_WEBUI_HOST="$HOST" HERMES_WEBUI_PORT="$PORT" \
      bash -c 'set -a; . "$0"; set +a; exec "$1" server.py' \
      "$ENV_FILE" "$INSTALL_DIR/.venv/bin/python" \
      > "$INSTALL_DIR/webui.log" 2>&1 & echo $! > "$INSTALL_DIR/webui.pid" )
  say "Started in the background (pid $(cat "$INSTALL_DIR/webui.pid")); log: $INSTALL_DIR/webui.log"
fi

ready=0
for _ in $(seq 1 45); do
  if curl -fsS --max-time 2 "http://$HOST:$PORT/health" >/dev/null 2>&1; then
    ready=1
    break
  fi
  sleep 1
done
if [ "$ready" != "1" ]; then
  if [ "$started_with_systemd" = "1" ]; then
    die "web app did not become healthy on http://$HOST:$PORT (check: journalctl --user -u $SERVICE -n 50)"
  fi
  die "web app did not become healthy on http://$HOST:$PORT (check: $INSTALL_DIR/webui.log)"
fi

if curl -fsS --max-time 10 "http://$HOST:$PORT/api/auth/status" | grep -q '"auth_enabled": true'; then
  say "Auth is enabled."
else
  say "WARNING: auth is not enabled; check $ENV_FILE and the unit." >&2
fi
status=$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "http://$HOST:$PORT/api/sessions")
if [ "$status" != "401" ]; then
  say "WARNING: /api/sessions returned $status without a login (expected 401)." >&2
fi

say ""
say "Master AI web app is running at http://$HOST:$PORT (loopback only)."
say "Sign in with the password you just chose. It is stored only in $ENV_FILE."
say "Remote access: put TLS or a reverse proxy in front; never expose the port directly."
say "Chrome extension: install from the store when published, or load the extension folder unpacked."
