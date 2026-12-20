"""Plan checklist panel in the fork (PROGRESS Sensei box 1).

Source-level checks for static/checklist.js, its CSS, and its wiring.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

REPO = Path(__file__).parent.parent
JS = (REPO / "static" / "checklist.js").read_text(encoding="utf-8")
CSS = (REPO / "static" / "checklist.css").read_text(encoding="utf-8")
INDEX = (REPO / "static" / "index.html").read_text(encoding="utf-8")


def test_checklist_js_parses():
    out = subprocess.run(
        ["node", "--check", str(REPO / "static" / "checklist.js")],
        capture_output=True, text=True,
    )
    assert out.returncode == 0, out.stderr


def test_wired_into_index():
    assert "checklist.js" in INDEX
    assert "checklist.css" in INDEX


def test_live_marks_and_collapse():
    assert "data-status=" in JS
    assert "is-collapsed" in JS
    assert "is-collapsed" in CSS
    assert "localStorage" in JS


def test_toggle_and_close_buttons_exist():
    assert "checklistToggleBtn" in JS
    assert "checklist-close-btn" in JS
    assert "checklist-collapse-btn" in JS


def test_phone_bottom_sheet():
    assert "@media (max-width: 900px)" in CSS
    assert "bottom: 152px" in CSS