"""Milestone brand contract: ninja icons and readable Master AI palette."""
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CSS = (ROOT / "static/style.css").read_text(encoding="utf-8")
INDEX = (ROOT / "static/index.html").read_text(encoding="utf-8")
BOOT = (ROOT / "static/boot.js").read_text(encoding="utf-8")


def _lum(hex_color):
    h = hex_color.lstrip("#")
    channels = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
              for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _ratio(a, b):
    hi, lo = sorted((_lum(a), _lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_brand_palette_is_default_and_keeps_other_skins():
    for color in ("#070907", "#064E3B", "#12806A", "#C8A96A", "#F2EAD9"):
        assert color in CSS
    assert '[data-skin="master-ai"]' in CSS
    assert "value:'master-ai'" in BOOT
    assert "m?m[1]:'master-ai'" in INDEX  # pre-paint fallback, legacy mapping intact
    assert "data-theme-val=\"dark\"" in INDEX  # other themes still selectable


@pytest.mark.parametrize("fg,bg", [
    ("#F2EAD9", "#070907"),
    ("#F2EAD9", "#064E3B"),
    ("#F2EAD9", "#0D6A56"),
    ("#C8A96A", "#070907"),
])
def test_body_text_passes_wcag_aa(fg, bg):
    assert _ratio(fg, bg) >= 4.5, f"{fg} on {bg}"


def test_ninja_icons_replace_old_mark():
    assert "08EBF1" not in (ROOT / "static/favicon.svg").read_text()
    assert "3889FD" not in (ROOT / "static/favicon.svg").read_text()
    assert "caduceus" not in INDEX
    assert "master-ai-ninja" not in INDEX  # no absolute source paths in shipped HTML
    pytest.importorskip("PIL")
    from PIL import Image
    for name, size in (("favicon-32.png", 32), ("favicon-192.png", 192),
                       ("favicon-512.png", 512), ("apple-touch-icon.png", 180)):
        im = Image.open(ROOT / "static" / name)
        assert im.size == (size, size)
        assert len(im.convert("RGB").getcolors(maxcolors=100000) or []) > 10
