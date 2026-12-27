# Master AI — Customer Install (Web App)

This is the customer path. It is **not** the Tailscale development setup on
Mary. A customer runs everything on their own machine; the default binding is
loopback with password auth on.

## Prerequisites

1. Master AI itself, installed with its `install.sh` (the CLI + Sensei on 8080).
   That installer also wires the Chrome extension's native-messaging bridge.
2. `python3` 3.11–3.13, `git`, `curl`.

## Install the web app

From a clone of this repo (or fetch just the script):

```bash
bash scripts/release/install-customer.sh
```

The installer:

- clones this fork at the release tag (`master-ai-webui-v0.2.1` by default)
  into `~/master-ai-webui` (or reuses that checkout),
- creates the venv and installs `requirements.txt`,
- asks the customer to type and confirm a password (never printed; saved to
  `~/.master-ai-webui/webui.env`, mode 600),
- writes `~/.config/systemd/user/master-ai-webui.service` with
  `HERMES_WEBUI_HOST=127.0.0.1`, `HERMES_WEBUI_PORT=18143`,
  `MASTER_AI_CHAT_BACKEND=sensei`, and `EnvironmentFile` for the password,
- starts it and verifies `/health`, `auth_enabled: true`, and a `401` on
  `/api/sessions` without a login.

On macOS (or with `MASTER_AI_WEBUI_NO_SYSTEMD=1`) it starts a background process
instead and writes `~/master-ai-webui/webui.pid` and `webui.log`.

Open `http://127.0.0.1:18143` and sign in with the password.

## Chrome extension

- `install.sh` registers the native-messaging host.
- Until the Chrome Web Store listing is live, load
  `~/scripts/sensei_extension` unpacked from `chrome://extensions` (Developer
  mode → Load unpacked). The store package is built with
  `bash sensei_extension/package.sh` and lands in
  `sensei_extension/dist/sensei-extension-v<version>.zip`.

## Remote access (optional, not the default)

The customer install binds `127.0.0.1` only. To reach it from another device,
use an SSH tunnel, or put TLS/a reverse proxy in front of it, and keep password
auth on. Do not expose the port directly and do not use someone else's
Tailscale network as the customer path.

## Update / rollback

The web app repo ships `scripts/release/deploy.sh` and `rollback.sh` for the
operator (Mary) install; for a customer reinstall, rerun the installer at a new
`MASTER_AI_WEBUI_REF` tag. The app data lives under the customer's own
`~/.hermes/webui` and `~/.master-ai-webui/`.
