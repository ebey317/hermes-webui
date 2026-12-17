"""Milestone 1: Master AI branding and fully vendored runtime assets."""
from pathlib import Path

ROOT = Path(".")

RUNTIME_FILES = [
    "static/index.html", "static/share.html", "static/manifest.json",
    "static/sw.js", "static/i18n.js", "static/messages.js", "static/boot.js",
    "static/terminal.js", "static/ui.js", "static/style.css",
    "static/pwa-startup.js", "static/workspace.js",
]

VENDOR = {
    "xterm": "5.3.0",
    "xterm-addon-fit": "0.8.0",
    "xterm-addon-web-links": "0.9.0",
    "prismjs": "1.29.0",
    "pdfjs-dist": "4.9.155",
    "mermaid": "10.9.3",
}


def test_no_runtime_cdn_or_google_fonts():
    for rel in RUNTIME_FILES:
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert "cdn.jsdelivr.net" not in text, rel
        assert "fonts.googleapis.com" not in text, rel
        assert "fonts.gstatic.com" not in text, rel


def test_vendored_packages_have_license_and_version():
    for name, version in VENDOR.items():
        base = ROOT / "static/vendor" / name
        assert (base / "LICENSE").is_file(), name
        assert (base / "VERSION").read_text().strip() == version, name


def test_user_facing_brand_is_master_ai():
    assert "<title>Master AI</title>" in (ROOT / "static/index.html").read_text()
    manifest = (ROOT / "static/manifest.json").read_text()
    assert '"name": "Master AI"' in manifest
    assert '"short_name": "Master AI"' in manifest
    sw = (ROOT / "static/sw.js").read_text()
    assert "master-ai-shell-" in sw
    assert "Master AI requires a server connection" in sw


def test_license_keeps_upstream_and_adds_master_ai():
    text = (ROOT / "LICENSE").read_text()
    assert "MIT License" in text
    assert "Copyright (c) 2025 Hermes Web UI Contributors" in text
    assert "Copyright (c) 2026 Master AI Contributors" in text
