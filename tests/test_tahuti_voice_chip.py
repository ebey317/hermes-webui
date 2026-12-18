"""A small read-only Tahuti voice chip in the web app title bar."""

import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_chip_is_mounted_without_sending_commands():
    index = (ROOT / "static/index.html").read_text(encoding="utf-8")
    assert 'id="tahutiVoiceChip"' in index
    assert 'id="tahutiVoiceState"' in index
    assert 'aria-live="polite"' in index
    assert 'src="static/tahuti_chip.js' in index
    assert "innerHTML" not in (ROOT / "static/tahuti_chip.js").read_text()


def test_chip_contract():
    js = (ROOT / "static/tahuti_chip.js").read_text(encoding="utf-8")
    for state in ("idle", "listening", "thinking", "speaking"):
        assert state in js
    assert "new EventSource(eventUrl())" in js
    assert "':8080/events'" in js
    assert "localStorage.getItem('tahuti_events_url')" in js
    assert "stream.onerror" in js
    assert "textContent" in js


def test_chip_state_behaviour():
    node = shutil.which("node")
    assert node, "node is required for the chip behaviour test"
    result = subprocess.run(
        [node, str(ROOT / "tests" / "tahuti_chip_behavior.js")],
        cwd=ROOT, capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "OK" in result.stdout
