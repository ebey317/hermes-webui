"""Slash menu mirror in the composer (PROGRESS Sensei box 5).

Source-level checks plus the node behavior test for static/slash_menu.js.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

REPO = Path(__file__).parent.parent
JS = (REPO / "static" / "slash_menu.js").read_text(encoding="utf-8")


def test_slash_menu_js_parses():
    out = subprocess.run(
        ["node", "--check", str(REPO / "static" / "slash_menu.js")],
        capture_output=True, text=True,
    )
    assert out.returncode == 0, out.stderr


def test_menus_mirror_hermes_families():
    for family in ("reasoning", "mode", "voice", "theme", "model", "clear", "agents"):
        assert f"{family}:" in JS, family


def test_left_right_wrap_around():
    assert "% row.values.length" in JS
    assert "'left'" in JS and "'right'" in JS


def test_behavior_js_passes():
    out = subprocess.run(
        ["node", str(REPO / "tests" / "slash_menu_behavior.js")],
        capture_output=True, text=True,
    )
    assert out.returncode == 0, out.stderr + out.stdout
    assert "PASS" in out.stdout