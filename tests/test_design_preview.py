"""Test: fenced HTML/SVG design preview (sandboxed iframe + export buttons)."""
import shutil
import subprocess
import json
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
eval(extractFunc('designPreviewSandbox'));
eval(extractFunc('designPreviewKind'));
eval(extractFunc('designPreviewFilename'));
let buf = '';
process.stdin.on('data', c => { buf += c; });
process.stdin.on('end', () => {
  const req = JSON.parse(buf || '{}');
  const out = {sandbox: designPreviewSandbox()};
  if (req.lang !== undefined) out.kind = designPreviewKind(req.lang, req.code || '');
  if (req.fkind !== undefined) out.filename = designPreviewFilename(req.fkind, req.idx || 0);
  process.stdout.write(JSON.stringify(out));
});
"""

@pytest.fixture(scope="module")
def driver_path(tmp_path_factory):
    p = tmp_path_factory.mktemp("design_driver") / "driver.js"
    p.write_text(_DRIVER_SRC, encoding="utf-8")
    return str(p)

def _run_driver(driver_path, payload):
    import json as _json
    result = subprocess.run(
        [NODE, driver_path, str(UI_JS_PATH)],
        input=_json.dumps(payload),
        capture_output=True,
        text=True,
        timeout=30,
    )
    if result.returncode != 0:
        raise RuntimeError(f"node driver failed: {result.stderr}")
    return _json.loads(result.stdout)

def test_sandbox_has_no_same_origin(driver_path):
    out = _run_driver(driver_path, {})
    assert out["sandbox"] == "allow-scripts"
    assert "allow-same-origin" not in out["sandbox"]

def test_kind_detects_html_and_svg(driver_path):
    out = _run_driver(driver_path, {"lang": "html", "code": "<div>hi</div>"})
    assert out["kind"] == "html"
    out2 = _run_driver(driver_path, {"lang": "svg", "code": "<svg></svg>"})
    assert out2["kind"] == "svg"

def test_filenames(driver_path):
    out = _run_driver(driver_path, {"fkind": "svg", "idx": 0})
    assert out["filename"].endswith(".svg")
    out2 = _run_driver(driver_path, {"fkind": "html", "idx": 1})
    assert out2["filename"].endswith(".html")

def test_wired_into_post_process():
    src = UI_JS_PATH.read_text(encoding="utf-8")
    assert "function renderDesignPreviews" in src
    assert "renderDesignPreviews(container)" in src
    assert "function designPreviewSandbox" in src

def test_iframe_uses_srcdoc_and_sandbox():
    src = UI_JS_PATH.read_text(encoding="utf-8")
    assert "html-preview-wrap design-preview" in src or "html-preview-wrap" in src
    assert "html-preview-iframe" in src
    assert 'setAttribute("sandbox"' in src
    assert "frame.srcdoc = source" in src or ".srcdoc = source" in src
    assert "allow-same-origin" not in src.split("function renderDesignPreviews")[1].split("function renderMermaidBlocks")[0].replace("PNG export is not possible without allow-same-origin", "")

def test_export_buttons_exist():
    src = UI_JS_PATH.read_text(encoding="utf-8")
    assert "design-export-png" in src
    assert "design-save-file" in src
    assert "Export PNG" in src
    assert "Save file" in src
    assert "PNG export is not possible without allow-same-origin" in src
    assert "designExportPngFromSvg" in src
    assert "canvas.toBlob" in src or 'toBlob' in src