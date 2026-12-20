"""Plan / Review / Auto mode state for the Master AI WebUI.

One operator-visible setting, persisted to a single small file so the choice
survives a reload, a new tab, and the Sensei CLI:

    ~/.master_ai_mode        one of: plan, review, auto

The file holds the bare word (no JSON) so it can be read or repaired from a
shell without a parser. Reads never create the file, the default is returned
instead. Writes are atomic (temp file plus os.replace) because the WebUI and
any other reader share this path.

Env overrides, used by the tests and useful for a one-off run:
    MASTER_AI_MODE_FILE   alternate path
    MASTER_AI_MODE        force a mode, ignoring the file (read only)

Nothing here executes anything. The mode is a label the UI and the agent read;
it carries no privileges of its own.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

MODES = ("plan", "review", "auto")
DEFAULT_MODE = "auto"
MODE_FILENAME = ".master_ai_mode"
PATH_ENV = "MASTER_AI_MODE_FILE"
MODE_ENV = "MASTER_AI_MODE"


def mode_path() -> Path:
    """Where the mode is stored right now (env override, else the home file)."""
    override = str(os.environ.get(PATH_ENV, "") or "").strip()
    if override:
        return Path(override).expanduser()
    return _account_home() / MODE_FILENAME


def _account_home() -> Path:
    """The real account home, as the Sensei CLI sees it. The WebUI service
    runs with HOME pointed at its own app folder, so Path.home() gave the app
    a private ~/.master_ai_mode the CLI never reads (2026-12-19). Same rule
    as api.sensei_adapter for Sensei's memory file."""
    try:
        import pwd

        return Path(pwd.getpwuid(os.getuid()).pw_dir)
    except (ImportError, KeyError, OSError):
        return Path.home()


def normalize(value) -> str | None:
    """Return the canonical mode name, or None when the value is not a mode."""
    text = str(value or "").strip().lower()
    return text if text in MODES else None


def get_mode() -> str:
    """Current mode. Never raises and never writes."""
    forced = normalize(os.environ.get(MODE_ENV, ""))
    if forced:
        return forced
    try:
        stored = normalize(mode_path().read_text(encoding="utf-8"))
    except OSError:
        return DEFAULT_MODE
    return stored or DEFAULT_MODE


def set_mode(value) -> str:
    """Validate and persist one mode. Raises ValueError on an unknown mode."""
    mode = normalize(value)
    if mode is None:
        raise ValueError("mode must be one of: " + ", ".join(MODES))
    path = mode_path()
    parent = path.parent
    parent.mkdir(parents=True, exist_ok=True)
    handle_fd, tmp_name = tempfile.mkstemp(prefix=".master_ai_mode.", dir=str(parent))
    try:
        with os.fdopen(handle_fd, "w", encoding="utf-8") as handle:
            handle.write(mode + "\n")
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return mode


def payload() -> dict:
    """The JSON body both /mode routes return."""
    return {"ok": True, "mode": get_mode(), "modes": list(MODES)}


def update(body) -> dict:
    """Apply a POST /mode body and return the new state.

    Raises ValueError for a missing or unknown mode so the route maps it to 400.
    """
    value = body.get("mode") if isinstance(body, dict) else None
    set_mode(value)
    return payload()