"""The voice chip reads Sensei's /events through the app's own origin."""

import io

from api.sensei_adapter import relay_sensei_events


class _Handler:
    def __init__(self):
        self.status = None
        self.headers = {}
        self.wfile = io.BytesIO()
        self.close_connection = False

    def send_response(self, code):
        self.status = code

    def send_header(self, k, v):
        self.headers[k] = v

    def end_headers(self):
        pass


class _Upstream(io.BytesIO):
    pass


def test_relay_passes_events_through_unchanged():
    wire = b"event: hello\ndata: {\"ts\": \"x\"}\n\nevent: heartbeat\ndata: {}\n\n"
    h = _Handler()
    assert relay_sensei_events(h, opener=lambda req, timeout: _Upstream(wire)) is True
    assert h.status == 200
    assert h.headers["Content-Type"] == "text/event-stream"
    assert h.wfile.getvalue() == wire
    assert h.close_connection is True


def test_relay_answers_503_when_sensei_is_down():
    def boom(req, timeout):
        raise OSError("connection refused")

    h = _Handler()
    assert relay_sensei_events(h, opener=boom) is True
    assert h.status == 503
    assert h.wfile.getvalue() == b""
