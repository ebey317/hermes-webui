"""Tahuti panel files and their browser-side behaviour."""

import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_panel_files_are_new_and_self_contained():
    html = (ROOT / "static/tahuti.html").read_text()
    js = (ROOT / "static/tahuti.js").read_text()
    css = (ROOT / "static/tahuti.css").read_text()
    assert "tahuti.js" in html and "tahuti.css" in html
    assert "innerHTML" not in js
    for control in ("tahutiTalk", "tahutiMute", "tahutiStop", "tahutiVoice", "tahutiHistory"):
        assert control in html
    for state in ("idle", "listening", "thinking", "speaking"):
        assert state in css and state in js


def test_panel_behavior():
    node = shutil.which("node")
    assert node, "node is required for the panel behaviour test"
    result = subprocess.run(
        [node, str(ROOT / "tests" / "tahuti_panel_behavior.js")],
        cwd=ROOT, capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "OK" in result.stdout
