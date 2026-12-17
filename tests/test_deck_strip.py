"""Test: deck strip preview (deck_builder JSON -> thumbnails + download link)."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).parent.parent.resolve()
UI_JS_PATH = REPO_ROOT / "static" / "ui.js"

NODE = shutil.which("node")

pytestmark = pytest.mark.skipif(NODE is None, reason="node not on PATH")

_DRIVER_SRC = r"""
const fs = require('fs');
const src = fs.readFileSync(process.argv[2], 'utf8');
function extractFunc(name) {
  const re = new RegExp('function\\s+' + name + '\\s*\\(');
  const start = src.search(re);
  if (start < 0) throw new Error(name + ' not found');
  let i = src.indexOf('{', start);
  let depth = 1; i++;
  while (depth > 0 && i < src.length) {
    if (src[i] === '{') depth++;
    else if (src[i] === '}') depth--;
    i++;
  }
  return src.slice(start, i);
}
eval(extractFunc('deckFromResultText'));
eval(extractFunc('deckStripUrls'));
eval(extractFunc('deckDownloadUrl'));
let buf = '';
process.stdin.on('data', c => { buf += c; });
process.stdin.on('end', () => {
  const deck = deckFromResultText(buf);
  if (!deck) { process.stdout.write(JSON.stringify({ok: false})); return; }
  process.stdout.write(JSON.stringify({
    ok: true,
    pptx: deck.pptx,
    slides: deck.slides || (deck.previews || []).length,
    urls: deckStripUrls(deck),
    download: deckDownloadUrl(deck),
  }));
});
"""


@pytest.fixture(scope="module")
def driver_path(tmp_path_factory):
    p = tmp_path_factory.mktemp("deck_driver") / "driver.js"
    p.write_text(_DRIVER_SRC, encoding="utf-8")
    return str(p)


def _run_driver(driver_path, text):
    result = subprocess.run(
        [NODE, driver_path, str(UI_JS_PATH)],
        input=text,
        capture_output=True,
        text=True,
        timeout=30,
    )
    if result.returncode != 0:
        raise RuntimeError(f"node driver failed: {result.stderr}")
    return json.loads(result.stdout)


FAKE_RESULT = (
    'Deck built. {"ok":true,"pptx":"/home/elijah/Desktop/Decks/foo.pptx",'
    '"previews":["a","b"],"slides":2} done.'
)


def test_deck_json_parses_from_prose(driver_path):
    out = _run_driver(driver_path, FAKE_RESULT)
    assert out["ok"] is True
    assert out["pptx"] == "/home/elijah/Desktop/Decks/foo.pptx"
    assert out["slides"] == 2


def test_strip_image_urls_point_at_deck_preview(driver_path):
    out = _run_driver(driver_path, FAKE_RESULT)
    assert out["urls"] == [
        "/deck-preview?path=%2Fhome%2Felijah%2FDesktop%2FDecks%2Ffoo.pptx&n=1",
        "/deck-preview?path=%2Fhome%2Felijah%2FDesktop%2FDecks%2Ffoo.pptx&n=2",
    ]


def test_download_link_points_at_media(driver_path):
    out = _run_driver(driver_path, FAKE_RESULT)
    assert out["download"] == (
        "api/media?path=%2Fhome%2Felijah%2FDesktop%2FDecks%2Ffoo.pptx&download=1"
    )


def test_non_deck_text_returns_null(driver_path):
    out = _run_driver(driver_path, "just a normal chat reply")
    assert out["ok"] is False


def test_render_wired_into_post_process():
    src = UI_JS_PATH.read_text(encoding="utf-8")
    assert "function renderDeckStrips" in src
    assert "renderDeckStrips(container)" in src
    assert "function deckFromResultText" in src
    assert "function deckStripUrls" in src
    assert "function deckDownloadUrl" in src


def test_builds_dom_with_textcontent():
    src = UI_JS_PATH.read_text(encoding="utf-8")
    assert "deck-download-link" in src
    assert ".textContent" in src
    assert "/deck-preview?path=" in src