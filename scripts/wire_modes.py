#!/usr/bin/env python3
"""Wire the Plan / Review / Auto mode switch into the WebUI.

Idempotent: re-running does nothing once both the script tag and the two
route handlers are present.
"""

from pathlib import Path

REPO = Path("/home/elijah/master-ai-webui-modes")
INDEX = REPO / "static" / "index.html"
ROUTES = REPO / "api" / "routes.py"

HTML_ANCHOR = '<script src="static/brand.js?v=__WEBUI_VERSION__"></script>'
HTML_TAG = '<script src="static/modes.js?v=__WEBUI_VERSION__"></script>'

GET_BLOCK = (
    '    if parsed.path in ("/api/mode", "/mode"):\n'
    '        from api import mode_state as _mode_state\n'
    '        return j(handler, _mode_state.payload())\n'
    '\n'
)

POST_BLOCK = (
    '    if parsed.path in ("/api/mode", "/mode"):\n'
    '        from api import mode_state as _mode_state\n'
    '        try:\n'
    '            return j(handler, _mode_state.update(body))\n'
    '        except ValueError as e:\n'
    '            return bad(handler, str(e))\n'
    '\n'
)

GET_ANCHOR = '    if parsed.path == "/api/session/yolo":'
POST_ANCHOR = '    # \u2500\u2500 YOLO mode toggle (POST) \u2500\u2500'


def wire_html() -> None:
    html = INDEX.read_text(encoding="utf-8")
    if HTML_TAG in html:
        print("index.html: modes.js already loaded")
        return
    if HTML_ANCHOR not in html:
        raise SystemExit("index.html: brand.js script tag not found")
    html = html.replace(HTML_ANCHOR, HTML_ANCHOR + "\n" + HTML_TAG, 1)
    INDEX.write_text(html, encoding="utf-8")
    print("index.html: added modes.js script tag")


def wire_routes() -> None:
    src = ROUTES.read_text(encoding="utf-8")
    if '"/api/mode"' in src:
        print("routes.py: mode routes already present")
        return
    idx = src.find(GET_ANCHOR)
    if idx < 0:
        raise SystemExit("routes.py: GET yolo anchor not found")
    src = src[:idx] + GET_BLOCK + src[idx:]
    idx = src.find(POST_ANCHOR)
    if idx < 0:
        raise SystemExit("routes.py: POST yolo anchor not found")
    src = src[:idx] + POST_BLOCK + src[idx:]
    ROUTES.write_text(src, encoding="utf-8")
    print("routes.py: added GET and POST /api/mode")


if __name__ == "__main__":
    wire_html()
    wire_routes()
    print("done")