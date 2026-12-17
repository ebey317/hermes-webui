"""Common AI proxy: real forwarding to a fake Sensei server on loopback."""
import io
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from urllib.parse import urlparse

import pytest

from api import common_ai_proxy as proxy

CAPTURED = []


class FakeSensei(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _reply(self, status, payload):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/skills/common-use-ai":
            self._reply(200, {"ok": True, "skill": "common-use-ai",
                              "modes": ["status", "audit", "email", "intake", "log"],
                              "sessions": [{"session_id": "s1", "done": False,
                                            "aborted": False, "interrupt_reason": None,
                                            "current_step": "ask_email"}]})
        else:
            self._reply(404, {"ok": False, "error": "not found"})

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        payload = json.loads(self.rfile.read(length) or b"{}")
        CAPTURED.append((self.path, payload))
        if self.path == "/skills/common-use-ai/decision":
            self._reply(409, {"ok": False, "error": "session is not waiting"})
        elif self.path == "/skills/common-use-ai/run":
            self._reply(200, {"ok": True, "skill": "common-use-ai",
                              "session_id": "s2", "current_step": "__end__",
                              "done": True, "aborted": False,
                              "interrupt_reason": None, "pending_step": None,
                              "artifact": "ok", "step_count": 3})
        else:
            self._reply(404, {"ok": False, "error": "not found"})


@pytest.fixture
def fake_sensei(monkeypatch):
    CAPTURED.clear()
    srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeSensei)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setenv(proxy.BASE_ENV, f"http://127.0.0.1:{srv.server_address[1]}")
    yield srv
    srv.shutdown()
    srv.server_close()
    thread.join(timeout=5)


def _handler(body=b"{}"):
    return SimpleNamespace(headers={"Content-Length": str(len(body))},
                           rfile=io.BytesIO(body))


def test_get_forwards_exact_shape(fake_sensei):
    body, status = proxy.forward(proxy.GET_PATH)
    assert status == 200 and body["ok"] is True
    assert body["modes"] == ["status", "audit", "email", "intake", "log"]
    assert body["sessions"][0]["session_id"] == "s1"


def test_handle_get_returns_true_and_writes_json(fake_sensei, monkeypatch):
    seen = []
    monkeypatch.setattr(proxy, "j", lambda handler, obj, status=200: seen.append((obj, status)))
    assert proxy.handle_get(_handler(), urlparse(proxy.GET_PATH)) is True
    assert seen[0][1] == 200 and seen[0][0]["skill"] == "common-use-ai"
    assert proxy.handle_get(_handler(), urlparse("/unrelated")) is False


def test_run_and_decision_forward_verbatim(fake_sensei, monkeypatch):
    seen = []
    monkeypatch.setattr(proxy, "j", lambda handler, obj, status=200: seen.append((obj, status)))
    run_body = json.dumps({"skill": "common-use-ai", "mode": "email",
                           "accounts": "example", "limit": 5}).encode()
    parsed = urlparse(proxy.POST_PATHS[0])
    assert proxy.handle_post(_handler(run_body), parsed) is True
    assert seen[-1][1] == 200 and seen[-1][0]["session_id"] == "s2"
    assert CAPTURED[-1] == (proxy.POST_PATHS[0],
                            {"skill": "common-use-ai", "mode": "email",
                             "accounts": "example", "limit": 5})

    decision = json.dumps({"skill": "common-use-ai", "session_id": "s2",
                           "decision": "approve", "mode_at_decision": "plan"}).encode()
    assert proxy.handle_post(_handler(decision), urlparse(proxy.POST_PATHS[1])) is True
    assert seen[-1][1] == 409 and seen[-1][0]["ok"] is False


def test_bad_json_and_non_dict_body_are_400(fake_sensei, monkeypatch):
    seen = []
    monkeypatch.setattr(proxy, "j", lambda handler, obj, status=200: seen.append((obj, status)))
    parsed = urlparse(proxy.POST_PATHS[0])
    assert proxy.handle_post(_handler(b"{"), parsed) is True
    assert seen[-1][1] == 400
    assert proxy.handle_post(_handler(b"[]"), parsed) is True
    assert seen[-1][1] == 400


def test_unreachable_sensei_is_plain_503(monkeypatch):
    import socket
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    monkeypatch.setenv(proxy.BASE_ENV, f"http://127.0.0.1:{port}")
    body, status = proxy.forward(proxy.GET_PATH)
    assert status == 503 and body["ok"] is False
    assert "not reachable" in body["error"]


def test_non_loopback_base_is_rejected(monkeypatch):
    monkeypatch.setenv(proxy.BASE_ENV, "http://example.com:8080")
    body, status = proxy.forward(proxy.GET_PATH)
    assert status == 500 and "loopback" in body["error"]


def test_available_only_when_the_skill_is_installed(monkeypatch):
    from api import common_ai_proxy as p

    monkeypatch.setattr(p, "_AVAILABLE_CACHE", None)
    with_skill = {"skills": [{"name": "other"}, {"name": "common-use-ai"}]}
    assert p.common_ai_available(fetch=lambda path: with_skill) is True

    monkeypatch.setattr(p, "_AVAILABLE_CACHE", None)
    assert p.common_ai_available(fetch=lambda path: {"skills": [{"name": "other"}]}) is False


def test_available_is_false_when_sensei_is_down_and_recovers_quickly(monkeypatch):
    from api import common_ai_proxy as p

    clock = [100.0]
    monkeypatch.setattr(p, "_AVAILABLE_CACHE", None)

    def down(path):
        raise OSError("down")

    assert p.common_ai_available(fetch=down, now=lambda: clock[0]) is False
    clock[0] += 6  # past the 5s miss window, well inside the 30s found window
    up = {"skills": [{"name": "common-use-ai"}]}
    assert p.common_ai_available(fetch=lambda path: up, now=lambda: clock[0]) is True
