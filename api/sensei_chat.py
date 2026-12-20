"""Read-only access to Sensei chat transcripts.

Sensei stores completed CLI conversations as ``<epoch>.chat`` files. The WebUI
sidebar treats them as read-only CLI sessions and the detail endpoint renders
the transcript without importing or mutating the source file.

The directory is ``~/.master_ai_chats`` by default. ``MASTER_AI_CHAT_DIR`` exists
so tests and installations can point the read-only source at a temp directory.
"""

from __future__ import annotations

import os
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from api.secret_redact import redact_secrets

SENSEI_CHAT_DIR_ENV = "MASTER_AI_CHAT_DIR"
SENSEI_CHAT_PREFIX = "sensei-chat-"
CHAT_FILE_RE = re.compile(r"^[0-9]{1,20}$")
# Any chat file name that is safe to open: letters, digits, _ . - and no "..".
# (Automated Pupil runs write names like pupil_e2e-smoke-1797.chat.)
SAFE_STEM_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,119}$")
# Chats written by test harnesses, not by Lijah: kept readable but out of the list.
AUTOMATED_STEM_RE = re.compile(r"^pupil_(e2e|plan-block|ev2)")
_API_REQUEST_RE = re.compile(r"^\[API REQUEST\]\s*source:\s*([A-Za-z0-9_-]+)")
_LINE_RE = re.compile(
    r"^\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}(?::\d{2})? [AP]M)\] (You|AI):[ \t]?(.*)$",
    re.MULTILINE,
)
_TIMESTAMP_FORMATS = (
    "%Y-%m-%d %I:%M:%S %p",
    "%Y-%m-%d %I:%M %p",
)
_TITLE_LIMIT = 160
_LIST_TTL_SECONDS = 5.0

_LIST_CACHE: tuple[tuple[Any, ...], list[dict[str, Any]], float] | None = None


def chat_dir() -> Path:
    """Return the Sensei chat directory, honoring the temp/test override."""
    raw = os.environ.get(SENSEI_CHAT_DIR_ENV)
    if raw:
        return Path(raw).expanduser()
    return _real_home() / ".master_ai_chats"


def _real_home() -> Path:
    """The user's real home folder, from the system user database.

    The web app service runs with a private HOME (so it never touches the
    user's own settings), but Sensei saves its chats under the real home.
    Reading $HOME here made the CLI sessions tab permanently empty.
    """
    try:
        import pwd

        return Path(pwd.getpwuid(os.getuid()).pw_dir)
    except (ImportError, KeyError, OSError):  # Windows or an unknown uid
        return Path.home()


def _timestamp_epoch(value: str) -> float:
    for fmt in _TIMESTAMP_FORMATS:
        try:
            return datetime.strptime(value, fmt).timestamp()
        except (TypeError, ValueError):
            continue
    return 0.0


def _api_ask(text: str) -> str | None:
    """The person's own words from an "[API REQUEST]" message, or None.

    The web app sends Sensei a long instruction preface, then "[USER PROMPT]",
    then the real ask, then sometimes a task list. Only the ask belongs on screen.
    """
    if not _API_REQUEST_RE.match(text.lstrip()):
        return None
    _, marker, ask = text.partition("[USER PROMPT]")
    if not marker:
        return None
    ask = re.split(r"\s*\[Current task list", ask)[0].strip()
    # Drop the app's own leading notes ([WEB APP: ...], [PLAN MODE: ...], [COMMON AI VOICE: ...]).
    return re.sub(r"^(?:\[(?:COMMON AI VOICE|WEB APP|PLAN MODE|REVIEW MODE)[^\]]*\]\s*)+", "", ask).strip()


def _parse_chat(path: Path) -> list[dict[str, Any]]:
    """Parse a Sensei .chat file into user/assistant messages.

    A transcript is timestamp-prefixed blocks. Continuation lines belong to the
    block that started them; ``[RUN ...]``/``[RUN RESULT]`` blocks are kept as
    part of the surrounding user message so the viewer stays faithful.
    """
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    matches = list(_LINE_RE.finditer(text))
    if not matches:
        return []
    messages: list[dict[str, Any]] = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        content = (match.group(3) + text[match.end():end]).strip()
        if not content:
            continue
        if match.group(2) == "You":
            content = _api_ask(content) or content
        content = redact_secrets(content)
        messages.append({
            "role": "user" if match.group(2) == "You" else "assistant",
            "content": content,
            "timestamp": _timestamp_epoch(match.group(1)),
        })
    return messages


def _file_created_at(path: Path, messages: list[dict[str, Any]]) -> float:
    if CHAT_FILE_RE.fullmatch(path.stem):
        try:
            return datetime.fromtimestamp(int(path.stem)).timestamp()
        except (OverflowError, OSError, ValueError):
            pass
    if messages:
        return messages[0]["timestamp"]
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def _title_from_messages(messages: list[dict[str, Any]]) -> str:
    for message in messages:
        if message.get("role") != "user":
            continue
        text = re.sub(r"\s+", " ", str(message.get("content") or "")).strip()
        if text:
            api = _API_REQUEST_RE.match(text)
            if api:
                # The real ask follows a [USER PROMPT] marker, before any task list.
                _, marker, ask = text.partition("[USER PROMPT]")
                ask = re.split(r"\s*\[Current task list", ask)[0].strip() if marker else ""
                return ask[:_TITLE_LIMIT] if ask else f"Agent task ({api.group(1)})"
            return text[:_TITLE_LIMIT]
    return "Sensei chat"


def _row_from_file(path: Path, stat_result: os.stat_result) -> dict[str, Any] | None:
    messages = _parse_chat(path)
    if not messages:
        return None
    last_message_at = messages[-1]["timestamp"]
    updated_at = last_message_at if last_message_at > 0 else float(stat_result.st_mtime or 0)
    return {
        "session_id": f"{SENSEI_CHAT_PREFIX}{path.stem}",
        "title": _title_from_messages(messages),
        "workspace": "",
        "model": None,
        "message_count": len(messages),
        "actual_message_count": len(messages),
        "user_message_count": sum(1 for m in messages if m.get("role") == "user"),
        "created_at": _file_created_at(path, messages),
        "updated_at": updated_at,
        "last_message_at": last_message_at,
        "pinned": False,
        "archived": False,
        "project_id": None,
        "profile": None,
        "source": "cli",
        "source_tag": "sensei_chat",
        "raw_source": "sensei_chat",
        "session_source": "cli",
        "source_label": "Sensei",
        "is_cli_session": True,
        "is_sensei_chat": True,
        "read_only": True,
    }


def list_sensei_chat_sessions() -> list[dict[str, Any]]:
    """Return read-only Sensei chat rows, newest first.

    A short cache keeps the sidebar polling from re-reading every transcript.
    The cache key includes every file's name, size, and mtime, so additions and
    edits invalidate it; writes are never made.
    """
    global _LIST_CACHE
    try:
        files = [
            (path, path.stat())
            for path in chat_dir().glob("*.chat")
            if not AUTOMATED_STEM_RE.match(path.stem)
        ]
    except OSError:
        return []
    files.sort(key=lambda item: item[1].st_mtime, reverse=True)
    key = (
        str(chat_dir()),
        tuple((path.name, stat.st_mtime_ns, stat.st_size) for path, stat in files),
    )
    now = time.monotonic()
    if _LIST_CACHE is not None:
        cached_key, cached_rows, expires_at = _LIST_CACHE
        if cached_key == key and now < expires_at:
            return [dict(row) for row in cached_rows]
    rows: list[dict[str, Any]] = []
    for path, stat_result in files:
        row = _row_from_file(path, stat_result)
        if row is not None:
            rows.append(row)
    # mtime is a file-system detail; transcript order is the message time.
    rows.sort(key=lambda row: row["updated_at"], reverse=True)
    _LIST_CACHE = (key, rows, now + _LIST_TTL_SECONDS)
    return [dict(row) for row in rows]


def _session_path(session_id: str) -> Path | None:
    if not session_id.startswith(SENSEI_CHAT_PREFIX):
        return None
    stem = session_id[len(SENSEI_CHAT_PREFIX):]
    if not SAFE_STEM_RE.fullmatch(stem) or ".." in stem:
        return None
    base = chat_dir().resolve()
    path = (base / f"{stem}.chat").resolve()
    try:
        path.relative_to(base)
    except ValueError:
        return None
    return path


def read_sensei_chat_session(session_id: str, *, include_messages: bool = True) -> dict[str, Any] | None:
    """Return one read-only Sensei transcript, or ``None`` if it is not one."""
    path = _session_path(session_id)
    if path is None:
        return None
    try:
        stat_result = path.stat()
    except OSError:
        return None
    messages = _parse_chat(path)
    if not messages:
        return None
    row = _row_from_file(path, stat_result)
    if row is None:
        return None
    row["profile"] = None
    if include_messages:
        row["messages"] = messages
    else:
        row.pop("messages", None)
    return row