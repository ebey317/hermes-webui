"""Thin, same-machine proxy for the Common AI skill routes.

These routes belong to Sensei's existing skill runtime; this module only
forwards the exact request/response shapes. It deliberately does not import or
modify the chat seam (api.routes / api.streaming).
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from typing import Any
from urllib.parse import urlparse

from api.helpers import j

BASE_ENV = "MASTER_AI_SENSEI_URL"
DEFAULT_BASE = "http://127.0.0.1:8080"
GET_PATH = "/skills/common-use-ai"
POST_PATHS = ("/skills/common-use-ai/run", "/skills/common-use-ai/decision")
TIMEOUT_S = 60


def sensei_base() -> str:
    """Only loopback is allowed — never turn this into an open proxy."""
    raw = os.environ.get(BASE_ENV, DEFAULT_BASE).strip().rstrip("/")
    parsed = urlparse(raw)
    if parsed.scheme != "http" or parsed.hostname not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError(f"{BASE_ENV} must be an http loopback URL")
    return raw


_AVAILABLE_CACHE: tuple[float, bool] | None = None
_FOUND_TTL_S = 30.0
_MISS_TTL_S = 5.0  # a down/starting Sensei must not hide the panel for long


def common_ai_available(fetch=None, now=time.monotonic) -> bool:
    """True only when Sensei actually has the common-use-ai skill installed.

    The Common AI panel is hidden otherwise, so a buyer who installs the
    engine and web app without the skill never sees a dead button.
    """
    global _AVAILABLE_CACHE
    stamp = now()
    if _AVAILABLE_CACHE is not None and stamp < _AVAILABLE_CACHE[0]:
        return _AVAILABLE_CACHE[1]
    found = False
    try:
        if fetch is None:
            from api.sensei_adapter import _sensei_get_json as fetch
        skills = fetch("/skills").get("skills", [])
        found = any(str(sk.get("name") or "").strip() == "common-use-ai" for sk in skills)
    except Exception:
        found = False
    _AVAILABLE_CACHE = (stamp + (_FOUND_TTL_S if found else _MISS_TTL_S), found)
    return found


def forward(path: str, payload: dict | None = None, method: str = "GET") -> tuple[Any, int]:
    try:
        base = sensei_base()
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}, 500
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if data else {}
    req = urllib.request.Request(base + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
            raw, status = resp.read(), int(resp.status)
    except urllib.error.HTTPError as exc:
        raw, status = exc.read(), int(exc.code)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return {"ok": False, "error": f"Sensei is not reachable at {base}: {type(exc).__name__}"}, 503
    try:
        return json.loads(raw or b"{}"), status
    except (ValueError, UnicodeDecodeError):
        return {"ok": False, "error": "Sensei sent an unreadable response"}, 502


def handle_get(handler: Any, parsed: Any) -> bool:
    if parsed.path != GET_PATH:
        return False
    body, status = forward(GET_PATH)
    j(handler, body, status)
    return True


def handle_post(handler: Any, parsed: Any) -> bool:
    if parsed.path not in POST_PATHS:
        return False
    try:
        length = int(handler.headers.get("Content-Length", 0))
    except (TypeError, ValueError):
        length = 0
    raw = handler.rfile.read(length) if length > 0 else b"{}"
    try:
        payload = json.loads(raw or b"{}")
    except (ValueError, UnicodeDecodeError):
        j(handler, {"ok": False, "error": "bad json"}, 400)
        return True
    if not isinstance(payload, dict):
        j(handler, {"ok": False, "error": "body must be a JSON object"}, 400)
        return True
    body, status = forward(parsed.path, payload, "POST")
    j(handler, body, status)
    return True
