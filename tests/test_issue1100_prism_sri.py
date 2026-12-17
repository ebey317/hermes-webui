"""Prism assets are vendored same-origin — no CDN, no SRI, no crossorigin needed."""
import re
from pathlib import Path


def test_prism_theme_link_has_no_integrity():
    """The prism-tomorrow.min.css link must not have an integrity attribute."""
    with open("static/index.html") as f:
        src = f.read()
    m = re.search(r'<link[^>]*id="prism-theme"[^>]*>', src)
    assert m, "prism-theme link must exist"
    assert "integrity=" not in m.group(0)


def test_prism_theme_link_is_vendored():
    """Prism CSS is served from the vendored copy, not a CDN."""
    with open("static/index.html") as f:
        src = f.read()
    m = re.search(r'<link[^>]*id="prism-theme"[^>]*href="([^"]*)"[^>]*>', src)
    assert m, "prism-theme link must have href"
    href = m.group(1)
    assert href.startswith("/static/vendor/prismjs/themes/"), href
    assert Path("." + href).is_file(), href


def test_prism_js_is_vendored():
    """Prism core and autoloader are local files with a local language path."""
    with open("static/index.html") as f:
        src = f.read()
    for name in ("prism-core.min.js", "prism-autoloader.min.js"):
        assert "/static/vendor/prismjs/" in src
        assert Path("static/vendor/prismjs").rglob(name)
    assert "Prism.plugins.autoloader.languages_path='/static/vendor/prismjs/components/'" in src
    assert not re.search(r"cdn\.jsdelivr\.net", src)


def test_vendored_prism_has_version_and_license():
    """The vendored package records its exact version and MIT license."""
    assert Path("static/vendor/prismjs/VERSION").read_text().strip() == "1.29.0"
    assert Path("static/vendor/prismjs/LICENSE").is_file()


def test_boot_js_set_resolved_theme_no_integrity():
    """_setResolvedTheme in boot.js must not re-apply integrity on theme switch."""
    with open("static/boot.js") as f:
        src = f.read()
    assert "_setResolvedTheme" in src
    assert not re.search(r'link\.integrity\s*=\s*["\']sha', src)
    assert "wantIntegrity" not in src
    assert re.search(r"link\.integrity\s*=\s*['\"]", src)
