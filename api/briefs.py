"""Common AI's daily briefs, shown on the web app's home screen.

Three briefs a day (Lijah's design): morning, midday (unfinished jobs), evening
roundup. Whatever writes them drops one small JSON file per brief:

    ~/.common_ai/briefs/<YYYY-MM-DD>-<morning|midday|evening>.json
    {"headline": "...", "items": [{"text": "...", "link": "https://..."}]}

This module only reads and cleans them. Anything that is not plain text or an
http(s)/in-app link is dropped, so a brief can never inject script into the page.
"""

from __future__ import annotations

import json
import os
import pwd
from datetime import date
from pathlib import Path

KINDS = ("morning", "midday", "evening")
ENV_DIR = "COMMON_AI_BRIEFS_DIR"
_MAX_ITEMS = 8


def briefs_dir() -> Path:
    override = os.environ.get(ENV_DIR, "").strip()
    if override:
        return Path(override).expanduser()
    try:
        home = Path(pwd.getpwuid(os.getuid()).pw_dir)
    except (KeyError, OSError):
        home = Path.home()
    return home / ".common_ai" / "briefs"


def _clean_link(value) -> str:
    link = str(value or "").strip()
    if link.startswith(("https://", "http://")) or (link.startswith("/") and not link.startswith("//")):
        return link[:500]
    return ""


def _clean_brief(kind: str, raw) -> dict | None:
    if not isinstance(raw, dict):
        return None
    headline = str(raw.get("headline") or "").strip()[:160]
    items = []
    for item in (raw.get("items") or [])[:_MAX_ITEMS]:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or "").strip()[:200]
        if text:
            items.append({"text": text, "link": _clean_link(item.get("link"))})
    if not headline and not items:
        return None
    return {"kind": kind, "headline": headline, "items": items}


def load_today(today: date | None = None) -> dict:
    day = (today or date.today()).isoformat()
    base = briefs_dir()
    out = []
    for kind in KINDS:
        try:
            raw = json.loads((base / f"{day}-{kind}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        brief = _clean_brief(kind, raw)
        if brief:
            out.append(brief)
    return {"date": day, "briefs": out}
