"""Same-origin proxy for Tahuti's voice bridge so phone/Tailscale pages work.

The browser never holds the bridge key: it is added here from the server
environment only. Loopback-only upstream keeps this from becoming an open proxy.
"""

from __future__ import annotations

import os
import re
import urllib.error
import urllib.request
from typing import Any
from urllib.parse import urlparse

BASE_ENV = "TAHUTI_BRIDGE_URL"
DEFAULT_BASE = "http://127.0.0.1:8002"
KEY_ENV = "VOICE_BRIDGE_API_KEY"
LISTEN = "/api/tahuti/listen"
EVENTS = "/api/tahuti/events"
AUDIO = "/api/tahuti/audio/"
_ID = re.compile(r"^[0-9a-f]{32}$")


def bridge_base() -> str:
    raw = os.environ.get(BASE_ENV, DEFAULT_BASE).strip().rstrip("/")
    parsed = urlparse(raw)
    if parsed.scheme != "http" or parsed.hostname not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError(f"{BASE_ENV} must be an http loopback URL")
    return raw


def _headers(extra: dict | None = None) -> dict:
    headers = dict(extra or {})
    key = os.environ.get(KEY_ENV, "").strip()
    if key:
        headers["x-api-key"] = key
    return headers


def _send(handler: Any, status: int, content_type: str, body: bytes) -> None:
    handler.send_response(status)
    handler.send_header("Content-Type", content_type)
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    if body:
        handler.wfile.write(body)


def handle_post(handler: Any, parsed: Any) -> bool:
    if parsed.path != LISTEN:
        return False
    try:
        base = bridge_base()
    except ValueError as exc:
        _send(handler, 500, "application/json", ('{"error":"' + str(exc) + '"}').encode())
        return True
    try:
        length = int(handler.headers.get("Content-Length", 0))
    except (TypeError, ValueError):
        length = 0
    raw = handler.rfile.read(length) if length > 0 else b""
    content_type = handler.headers.get("Content-Type", "application/octet-stream")
    request = urllib.request.Request(
        base + "/tahuti/listen", data=raw, method="POST",
        headers=_headers({"Content-Type": content_type}),
    )
    try:
        with urllib.request.urlopen(request, timeout=90) as upstream:
            _send(handler, upstream.status,
                  upstream.headers.get("Content-Type", "application/json"), upstream.read())
    except urllib.error.HTTPError as exc:
        _send(handler, exc.code, "application/json", exc.read() or b'{"error":"upstream"}')
    except Exception:
        _send(handler, 502, "application/json", b'{"error":"voice bridge unavailable"}')
    return True


def handle_get(handler: Any, parsed: Any) -> bool:
    if parsed.path == EVENTS:
        return _relay_events(handler)
    if not parsed.path.startswith(AUDIO):
        return False
    goal_id = parsed.path[len(AUDIO):]
    if not _ID.fullmatch(goal_id):
        _send(handler, 400, "application/json", b'{"error":"bad goal id"}')
        return True
    try:
        base = bridge_base()
    except ValueError as exc:
        _send(handler, 500, "application/json", ('{"error":"' + str(exc) + '"}').encode())
        return True
    request = urllib.request.Request(base + "/tahuti/audio/" + goal_id, headers=_headers())
    try:
        with urllib.request.urlopen(request, timeout=60) as upstream:
            _send(handler, upstream.status,
                  upstream.headers.get("Content-Type", "audio/mpeg"), upstream.read())
    except urllib.error.HTTPError as exc:
        _send(handler, exc.code, "application/json", exc.read() or b'{"error":"upstream"}')
    except Exception:
        _send(handler, 502, "application/json", b'{"error":"voice bridge unavailable"}')
    return True


def _relay_events(handler: Any) -> bool:
    try:
        base = bridge_base()
    except ValueError as exc:
        _send(handler, 500, "application/json", ('{"error":"' + str(exc) + '"}').encode())
        return True
    request = urllib.request.Request(base + "/tahuti/events", headers=_headers())
    try:
        upstream = urllib.request.urlopen(request, timeout=30)
    except Exception:
        _send(handler, 503, "text/plain", b"")
        return True
    handler.send_response(200)
    handler.send_header("Content-Type", "text/event-stream")
    handler.send_header("Cache-Control", "no-cache")
    handler.end_headers()
    try:
        while True:
            line = upstream.readline()
            if not line:
                break
            handler.wfile.write(line)
            if line in (b"\n", b"\r\n"):
                handler.wfile.flush()
    except Exception:
        pass
    finally:
        try:
            upstream.close()
        except Exception:
            pass
    return True
