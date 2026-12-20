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
import re
from datetime import date
from pathlib import Path
from urllib.parse import unquote, urlsplit

KINDS = ("morning", "midday", "evening")
ENV_DIR = "COMMON_AI_BRIEFS_DIR"
_MAX_ITEMS = 8
_MD_MAX_ITEMS = 30
_DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_BULLET_RE = re.compile(r"^\s*-\s+(.*)$")
_MD_LINK_RE = re.compile(r"\s+—\s+\[([^\]]*)\]\((.*)\)\s*$")
_FILE_URI_RE = re.compile(r"^file:///\S*$")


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


def _read_brief_file(base: Path, name: str) -> str:
    """Read one brief file, refusing anything that is not a real file
    directly inside the briefs folder (no symlink escape, no traversal)."""
    path = base / name
    if path.is_symlink() or not path.is_file():
        return ""
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, ValueError):
        return ""


def _source_label(file_uri: str) -> str:
    """'file:///home/u/MD/PROGRESS.md#L61' -> 'PROGRESS.md #L61'.

    Shown as plain text next to the item, so the reader can see where the
    line came from without the card becoming a file browser."""
    try:
        parts = urlsplit(file_uri)
        name = Path(unquote(parts.path)).name
    except ValueError:
        return ""
    if not name:
        return ""
    fragment = f" #{parts.fragment}" if parts.fragment else ""
    return f"{name}{fragment}"[:120]


def _md_item(bullet: str) -> dict:
    text = bullet.strip()
    link = ""
    source = ""
    match = _MD_LINK_RE.search(text)
    if match:
        text = text[: match.start()].rstrip()
        url = match.group(2).strip()
        if _clean_link(url):
            link = url[:500]
        elif _FILE_URI_RE.match(url):
            # file links are provenance data, shown as text by the card,
            # never turned into clickable anchors.
            link = url[:500]
            source = _source_label(url)
    return {"text": text[:200], "link": link, "source": source}


def _parse_markdown(raw: str) -> dict | None:
    """Parse a brief_writer.py markdown brief into headline + items."""
    paragraphs: list[str] = []
    bullets: list[str] = []
    first_heading = ""
    current: list[str] = []
    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped:
            if current:
                paragraphs.append(" ".join(current))
                current = []
            continue
        if stripped.startswith("#"):
            if current:
                paragraphs.append(" ".join(current))
                current = []
            if not first_heading and stripped.startswith("# "):
                first_heading = stripped[2:].strip()
            continue
        bullet = _BULLET_RE.match(line)
        if bullet:
            if current:
                paragraphs.append(" ".join(current))
                current = []
            bullets.append(bullet.group(1).strip())
            continue
        current.append(stripped)
    if current:
        paragraphs.append(" ".join(current))
    # Headline: the plain-words count line under the title when there is
    # one, otherwise the title itself.
    headline = paragraphs[0] if paragraphs else first_heading
    items = []
    for bullet in bullets[:_MD_MAX_ITEMS]:
        item = _md_item(bullet)
        if item["text"]:
            items.append(item)
    if not headline and not items:
        return None
    return {"headline": headline[:160], "items": items}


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


def load_today(today: "date | str | None" = None) -> dict:
    if today is None:
        day = date.today().isoformat()
    elif isinstance(today, date):
        day = today.isoformat()
    else:
        day = str(today)
    if not _DAY_RE.match(day):
        return {"date": day, "briefs": []}
    base = briefs_dir()
    out = []
    for kind in KINDS:
        raw = ""
        json_raw = _read_brief_file(base, f"{day}-{kind}.json")
        if json_raw:
            try:
                raw = json.loads(json_raw)
            except (OSError, ValueError):
                raw = ""
        brief = _clean_brief(kind, raw) if raw else None
        if not brief:
            md_raw = _read_brief_file(base, f"{day}-{kind}.md")
            if md_raw:
                brief = _parse_markdown(md_raw)
        if brief:
            out.append({"kind": kind, **brief})
    return {"date": day, "briefs": out}
