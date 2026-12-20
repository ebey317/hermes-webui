"""Route-level coverage for GET /api/briefs/today (the Today card's feed).

The route is read-only and takes no path from the request: the briefs
folder is fixed server-side (~/ .common_ai/briefs, overridable only by an
environment variable for tests) and file names are constructed from the
server's own date plus a fixed kind whitelist. These tests pin that
contract with the same in-process handler harness the repo already uses.
"""

from __future__ import annotations

import json
import re
from datetime import date
from urllib.parse import urlparse

TODAY = date.today().isoformat()

DAY = "2026-12-18"

MORNING_MD = """\
# Morning brief — 2026-12-18

3 open items in the project right now.

## Still open

- 7. Ctrl+K command palette, context meter — [source](file:///home/u/MD/PROGRESS.md#L61)
"""


class _FakeHandler:
    def __init__(self):
        self.status = None
        self.sent_headers = []
        self.body = bytearray()
        self.wfile = self
        self.headers = {}

    def send_response(self, status):
        self.status = status

    def send_header(self, name, value):
        self.sent_headers.append((name, value))

    def end_headers(self):
        pass

    def write(self, data):
        self.body.extend(data)

    def header(self, name):
        for key, value in self.sent_headers:
            if key.lower() == name.lower():
                return value
        return None


def _get_today(url: str = "http://example.com/api/briefs/today"):
    """handle_get returns None for branches that answer via helpers.j()
    (the fork's JSON writer); the observable contract is the written
    response: status 200 + a JSON body containing 'briefs'."""
    from api import routes

    handler = _FakeHandler()
    routes.handle_get(handler, urlparse(url))
    body = json.loads(bytes(handler.body).decode("utf-8"))
    return handler, body


def test_route_returns_todays_brief(tmp_path, monkeypatch):
    monkeypatch.setenv("COMMON_AI_BRIEFS_DIR", str(tmp_path))
    (tmp_path / f"{TODAY}-morning.md").write_text(MORNING_MD, encoding="utf-8")
    handler, body = _get_today()
    assert handler.status == 200
    assert (handler.header("Content-Type") or "").startswith("application/json")
    assert [b["kind"] for b in body["briefs"]] == ["morning"]
    assert body["briefs"][0]["items"][0]["text"] == (
        "7. Ctrl+K command palette, context meter"
    )
    assert body["briefs"][0]["items"][0]["source"] == "PROGRESS.md #L61"


def test_route_empty_day_is_a_calm_empty_list(tmp_path, monkeypatch):
    monkeypatch.setenv("COMMON_AI_BRIEFS_DIR", str(tmp_path / "empty"))
    handler, body = _get_today()
    assert handler.status == 200
    assert body["briefs"] == []
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", body["date"]), body["date"]


def test_route_never_reads_a_path_from_the_request(tmp_path, monkeypatch):
    """Query strings cannot change what is read; the folder is fixed server-side."""
    monkeypatch.setenv("COMMON_AI_BRIEFS_DIR", str(tmp_path / "empty"))
    base = _get_today()[1]
    for hostile in (
        "http://example.com/api/briefs/today?day=../../etc/passwd",
        "http://example.com/api/briefs/today?dir=/etc&kind=morning",
    ):
        handler, body = _get_today(hostile)
        assert handler.status == 200, hostile
        assert body["briefs"] == base["briefs"], hostile
