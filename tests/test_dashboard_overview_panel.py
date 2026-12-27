"""Static guards for the in-app Dashboard panel.

The original external probe link stays in the DOM (hidden by default) for the
dashboard-link tests, but the nav now also exposes a real in-app Dashboard
panel backed by existing read-only APIs.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_in_app_dashboard_panel_is_wired():
    html = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
    js = (ROOT / "static" / "panels.js").read_text(encoding="utf-8")
    css = (ROOT / "static" / "style.css").read_text(encoding="utf-8")
    assert 'id="mainDashboard"' in html
    assert 'data-panel="dashboard"' in html
    assert "'dashboard'" in js
    assert "async function loadDashboardOverview" in js
    assert "/api/health/agent" in js
    assert "/api/sessions?limit=5" in js
    assert "/api/skills/usage" in js
    assert "showing-dashboard" in css
    assert "main.main > #mainDashboard" in css


def test_external_probe_link_remains_available():
    html = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
    assert 'data-dashboard-link' in html
    assert 'openHermesDashboard' in html
