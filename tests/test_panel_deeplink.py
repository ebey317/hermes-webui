"""Tahuti can open the web app on a named panel via /?panel=<slug>."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BOOT = (ROOT / "static/boot.js").read_text(encoding="utf-8")
INDEX = (ROOT / "static/index.html").read_text(encoding="utf-8")


def test_deep_link_reads_and_validates_the_panel_slug():
    assert "new URLSearchParams(location.search).get('panel')" in BOOT
    assert "/^[a-z][a-z0-9-]{0,31}$/.test(_wantPanel)" in BOOT


def test_deep_link_uses_the_existing_panel_switcher():
    assert "switchPanel(_wantPanel,{fromRailClick:true})" in BOOT
    assert "typeof switchPanel==='function'" in BOOT


def test_common_ai_panel_still_exists():
    assert 'data-panel="common-ai"' in INDEX
