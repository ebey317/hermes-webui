# Master AI Web App — Release, Rollback, Backup, Exposure

This is the operator guide for the Master AI web app (the `master-ai-webui-fork`).
It covers the live user service on this machine (`master-ai-webui.service`),
the release workflow, backups, and the external-user gates.

## What a release is

- A git tag on the fork (for example `master-ai-webui-v0.2.0`).
- A clean git worktree at that tag, served by the existing venv:
  `~/master-ai-webui-release` → `WorkingDirectory=` in the user unit.
- Build the extension separately: `bash sensei_extension/package.sh` in
  `~/projects/master-ai-cli`; it writes
  `sensei_extension/dist/sensei-extension-v<version>.zip` and refuses personal
  data in runtime files. Never upload to the Chrome Web Store without explicit
  approval.

The live unit uses `ExecStart=~/master-ai-webui-fork/.venv/bin/python server.py`;
the source file comes from `WorkingDirectory`, so a tag deploy does not require
copying the venv.

## Deploy a tag (clean build)

```bash
cd ~/master-ai-webui-fork
bash scripts/release/deploy.sh master-ai-webui-v0.2.0
```

The script creates/updates `~/master-ai-webui-release` at the tag, backs up the
unit to `~/.config/systemd/user/master-ai-webui.service.bak-<timestamp>`,
switches `WorkingDirectory`, reloads and restarts the user unit, and checks
`/health` and `/api/auth/status`. On a failed check it restores the unit and
restarts the previous tree.

Do not deploy from a dirty worktree. Check `git status --short` first.

## Roll back

```bash
cd ~/master-ai-webui-fork
bash scripts/release/rollback.sh \
  ~/.config/systemd/user/master-ai-webui.service.bak-<timestamp>
```

The previous unit (and its `WorkingDirectory`, e.g. the test checkout or an
older tag worktree) is restored and the service restarted. The release worktree
stays on disk for inspection.

## Backup and restore

The live state lives under `~/.master-ai-webui/` (web UI state, settings,
`webui.env` if auth is opted in) plus the user unit.

```bash
cd ~/master-ai-webui-fork
bash scripts/release/backup.sh                 # -> ~/backups/master-ai-webui/<stamp>.tar.gz (mode 600)
bash scripts/release/restore.sh <backup.tar.gz> # inspect in a temp dir, live untouched
```

For a deliberate live restore: stop the user unit, run
`bash scripts/release/restore.sh <backup.tar.gz> --to "$HOME"`, then start the
unit and verify `/health`, `/`, and `/api/sessions`.

## Auth and exposure

- **Local single-user install (default here):** auth stays **off**. Bind to the
  Tailscale/LAN address (`HERMES_WEBUI_HOST`), never a public interface.
- **External users:** set a password the owner chooses in
  `~/.master-ai-webui/webui.env` (`HERMES_WEBUI_PASSWORD=...`, mode 600), add
  `EnvironmentFile=~/.master-ai-webui/webui.env` to the unit, restart, and
  verify: `/login` 200, `/api/sessions` 401 without a cookie, `POST
  /api/auth/login` 200, `/api/sessions` 200 with the cookie, `/health` 200.
  Never generate and enable a password the owner has not seen.
- **HTTPS:** use `HERMES_WEBUI_TLS_CERT` / `HERMES_WEBUI_TLS_KEY` or put a
  reverse proxy in front. Preserve service-worker update fetches through the
  proxy (see `docs/troubleshooting.md`). Do not expose the app without auth.

## Health and verification

- `GET /health` — process check (200).
- `GET /api/auth/status` — reports `auth_enabled`, `password_auth_enabled`.
- `GET /api/sessions` — sidebar data (auth-gated only when auth is on).
- `GET /api/health/agent` — dashboard agent tile. When the service runs with a
  sandbox `HOME`, the gateway status helper falls back to the login user's
  `~/.hermes/hermes-agent`; the tile shows the real gateway state instead of
  `unknown`.
- Security headers (`X-Content-Type-Options`, `X-Frame-Options`,
  `Referrer-Policy`, CSP report-only) are sent by the app; verify them on the
  live `/` response after a deploy.
