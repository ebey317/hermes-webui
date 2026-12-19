"""The web app proxies Tahuti bridge routes without exposing the key."""

import io
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from api import tahuti_bridge_proxy as proxy  # noqa: E402

KEY = "server-only-key-9f7a"


class FakeBridge(BaseHTTPRequestHandler):
    requests = []

    def log_message(self, *args):
        pass

    def _reply(self, body, content_type):
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        type(self).requests.append(("POST", self.path, raw,
                                    self.headers.get("Content-Type"),
                                    self.headers.get("x-api-key")))
        self._reply(json.dumps({"transcript": "hello", "goal_id": "a" * 32}).encode(),
                    "application/json")

    def do_GET(self):
        type(self).requests.append(("GET", self.path, b"", None, self.headers.get("x-api-key")))
        if self.path.startswith("/tahuti/audio/"):
            self._reply(b"ID3mp3", "audio/mpeg")
        elif self.path == "/tahuti/events":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            self.wfile.write(b'event: tahuti_state\ndata: {"state":"idle"}\n\n')
        else:
            self.send_response(404)
            self.end_headers()


class Handler:
    def __init__(self, body=b"", headers=None):
        self.rfile = io.BytesIO(body)
        self.headers = headers or {}
        self.wfile = io.BytesIO()
        self.status = None
        self.sent = {}

    def send_response(self, status):
        self.status = status

    def send_header(self, key, value):
        self.sent[key] = value

    def end_headers(self):
        pass


def _server(monkeypatch):
    FakeBridge.requests = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeBridge)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setenv("TAHUTI_BRIDGE_URL", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setenv("VOICE_BRIDGE_API_KEY", KEY)
    return server, thread


def test_listen_proxy_forwards_audio_and_adds_server_key(monkeypatch):
    server, thread = _server(monkeypatch)
    try:
        handler = Handler(
            b"--form audio bytes--",
            {"Content-Length": str(len(b"--form audio bytes--")),
             "Content-Type": "multipart/form-data; boundary=x"},
        )
        assert proxy.handle_post(handler, urlparse("/api/tahuti/listen")) is True
        assert handler.status == 200
        assert json.loads(handler.wfile.getvalue())["transcript"] == "hello"
        method, path, raw, content_type, sent_key = FakeBridge.requests[0]
        assert (method, path) == ("POST", "/tahuti/listen")
        assert raw == b"--form audio bytes--" and content_type.startswith("multipart/")
        assert sent_key == KEY
        assert KEY.encode() not in handler.wfile.getvalue()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_audio_proxy_validates_id_and_streams_mp3(monkeypatch):
    server, thread = _server(monkeypatch)
    try:
        bad = Handler()
        assert proxy.handle_get(bad, urlparse("/api/tahuti/audio/not-an-id")) is True
        assert bad.status == 400 and not FakeBridge.requests
        good = Handler()
        assert proxy.handle_get(good, urlparse("/api/tahuti/audio/" + "b" * 32)) is True
        assert good.status == 200 and good.wfile.getvalue() == b"ID3mp3"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_events_proxy_relays_state_without_the_key(monkeypatch):
    server, thread = _server(monkeypatch)
    try:
        handler = Handler()
        assert proxy.handle_get(handler, urlparse("/api/tahuti/events")) is True
        assert handler.status == 200
        body = handler.wfile.getvalue()
        assert b"event: tahuti_state" in body and KEY.encode() not in body
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
