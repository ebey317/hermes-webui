"""Common AI first-run (B4, 2026-12-20): the plain-words start for a new person.

Two questions, no settings: what should I call you, and what is one thing you
could use help with right now. The answers are kept in one small file so the
card is shown once, and the name reaches the relative's voice block.

    ~/.master_ai_first_run.json   {"done": true, "name": "..."}

Only active while the relative voice is on (api.sensei_adapter), so the owner's
own web app never shows it. Nothing here shows a model name, a key or a
provider. Env MASTER_AI_FIRST_RUN_FILE overrides the path (tests, one-off runs).
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path

FILENAME = ".master_ai_first_run.json"
PATH_ENV = "MASTER_AI_FIRST_RUN_FILE"
NAME_MAX = 40
ASK_MAX = 600

_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def state_path() -> Path:
    override = str(os.environ.get(PATH_ENV, "") or "").strip()
    if override:
        return Path(override).expanduser()
    from api.sensei_adapter import _home_dir

    return _home_dir() / FILENAME


def _read() -> dict:
    try:
        data = json.loads(state_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def clean_name(value) -> str:
    """A name safe to put in a prompt: one line, no brackets, short."""
    text = _CONTROL.sub(" ", str(value or ""))
    text = text.replace("[", "").replace("]", "")
    return " ".join(text.split())[:NAME_MAX]


def person_name() -> str:
    return clean_name(_read().get("name"))


def enabled() -> bool:
    from api.sensei_adapter import relative_soul_text

    return bool(relative_soul_text())


def status() -> dict:
    """What the page needs: is the card on, has it been done, and the name."""
    on = enabled()
    data = _read() if on else {}
    return {"enabled": on, "done": bool(data.get("done")), "name": clean_name(data.get("name"))}


def save(name, ask=None) -> dict:
    """Record the answers and mark the first run done. Refused when the relative
    voice is off. The ask is not stored: the page sends it as the first chat
    message, and the chat is the record."""
    if not enabled():
        raise ValueError("first run is not turned on")
    path = state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps({"done": True, "name": clean_name(name)})
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".first_run_")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(payload)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return status()
