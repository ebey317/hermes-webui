"""Today card: shows the real daily briefs on the web app's home view.

- static/briefs.js renders GET /api/briefs/today as a small card stack:
  collapsed (headline + first 3 items + "Show full brief"), source links
  shown as text, one calm line when no brief exists, silent when the
  backend is down.
- api/briefs.py reads only today's morning/midday/evening files from the
  fixed server-side folder (no path from the request, symlinks refused).
- tests/today_card_behavior.js runs the real briefs.js in node.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INDEX = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
JS = (ROOT / "static" / "briefs.js").read_text(encoding="utf-8")


def test_card_is_wired_into_index_with_styles():
    assert "static/briefs.js" in INDEX
    assert "static/briefs.css" in INDEX
    assert (ROOT / "static" / "briefs.css").exists()


def test_briefs_js_is_text_only():
    """textContent only; the card must never inject HTML from a brief file."""
    assert "innerHTML" not in JS
    assert "insertAdjacentHTML" not in JS


def test_card_behaviour():
    node = shutil.which("node")
    assert node, "node is required for the Today card behaviour test"
    result = subprocess.run(
        [node, str(ROOT / "tests" / "today_card_behavior.js")],
        cwd=ROOT, capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "OK" in result.stdout
