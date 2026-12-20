"""Composer work mode is one button that cycles Plan -> Review -> Auto
(2026-12-19, Lijah: three pills took too much room). Runs the real
static/brand.js in node against a minimal page and a fake /api/mode."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

BRAND = Path(__file__).resolve().parents[1] / "static" / "brand.js"

HARNESS = r"""
const els = {};
function el(tag) {
  const e = { tag, style: {}, dataset: {}, attrs: {}, children: [], listeners: {}, textContent: '',
    className: '', id: '',
    setAttribute(k, v) { this.attrs[k] = v; },
    addEventListener(k, f) { this.listeners[k] = f; },
    appendChild(c) { this.children.push(c); if (c.id) els[c.id] = c; return c; },
    querySelector() { return null; },
    querySelectorAll() { return []; },
    classList: { toggle() {}, add() {} } };
  return e;
}
const host = el('div');
host.insertBefore = function (c) { this.children.push(c); els[c.id] = c; c.children.forEach(k => { if (k.id) els[k.id] = k; }); };
global.window = global;
global.document = {
  readyState: 'complete',
  documentElement: { dataset: {}, classList: { add() {}, toggle() {} }, style: { setProperty() {}, removeProperty() {} } },
  querySelector(sel) { return sel === '.composer-left' ? host : null; },
  getElementById(id) { return els[id] || null; },
  createElement: el,
  addEventListener() {},
};
const posts = [];
let serverMode = process.argv[3];
global.fetch = function (url, opts) {
  let body = {};
  if (url === '/api/mode' && opts && opts.method === 'POST') {
    const sent = JSON.parse(opts.body); posts.push(sent.mode); serverMode = sent.mode; body = { mode: serverMode };
  } else if (url === '/api/mode') { body = { mode: serverMode }; }
  return Promise.resolve({ json: () => Promise.resolve(body) });
};
require(process.argv[2]);
const tick = () => new Promise(r => setTimeout(r, 0));
(async () => {
  await tick(); await tick();
  const btn = els.modeToggle;
  const seen = [btn.textContent];
  for (let i = 0; i < 3; i++) { btn.listeners.click(); await tick(); await tick(); seen.push(btn.textContent); }
  const pills = Object.keys(els).filter(k => k === 'modeToggle').length;
  console.log(JSON.stringify({ seen, posts, title: btn.title, wrapChildren: els.modePills.children.length, pills }));
})();
"""


def _run(tmp_path, start_mode):
    if not shutil.which("node"):
        pytest.skip("node not installed")
    h = tmp_path / "harness.js"
    h.write_text(HARNESS)
    out = subprocess.run(["node", str(h), str(BRAND), start_mode], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_one_button_shows_the_server_mode_and_cycles(tmp_path):
    r = _run(tmp_path, "review")
    assert r["seen"] == ["Review", "Auto", "Plan", "Review"]
    assert r["posts"] == ["auto", "plan", "review"]
    assert r["pills"] == 1


def test_title_says_what_the_next_click_does(tmp_path):
    r = _run(tmp_path, "plan")
    assert r["title"].startswith("Plan: ")
    assert r["title"].endswith("Click for Review.")


def test_unknown_server_mode_shows_auto(tmp_path):
    r = _run(tmp_path, "banana")
    assert r["seen"][0] == "Auto"
