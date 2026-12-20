"""Plan letter card buttons (box 6). Runs the real static/plan_letter.js in node
against a small fake page and presses the buttons.
Oracle: the spec's item 5 (card with Go ahead / Edit / Stop, keyboard reachable,
details collapsed) and the CLI rule that Go ahead still confirms each step (Review).
Wrong behaviours caught: Stop sending anything, Go ahead staying in Plan mode or
not sending, Edit sending instead of prefilling, arrows not moving between buttons,
details open by default, a decision forgotten after a reload."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

JS = Path(__file__).resolve().parents[1] / "static" / "plan_letter.js"

HARNESS = r"""
const fs = require('fs');
const store = {};
global.localStorage = { getItem: k => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } };
function el(tag) {
  const e = { tag, children: [], dataset: {}, listeners: {}, className: '', hidden: false, textContent: '', _attrs: {},
    appendChild(c) { this.children.push(c); c.parent = this; return c; },
    setAttribute(k, v) { this._attrs[k] = v; },
    addEventListener(t, f) { (this.listeners[t] = this.listeners[t] || []).push(f); },
    fire(t, ev) { (this.listeners[t] || []).forEach(f => f(ev || {})); },
    classList: { add: c => { e.className += ' ' + c; } },
    focus() { global.document.activeElement = this; },
    querySelectorAll(sel) { return all(this).filter(n => n.tag === sel); } };
  return e;
}
function all(n) { return n.children.reduce((a, c) => a.concat([c], all(c)), []); }
const sent = { fetch: [], events: [], send: 0 };
const msg = el('textarea'); msg.value = ''; msg.dispatchEvent = () => {}; msg.setSelectionRange = () => {};
global.document = { createElement: el, getElementById: id => (id === 'msg' ? msg : null), activeElement: null,
  dispatchEvent: e => sent.events.push(e), readyState: 'complete', addEventListener() {} };
global.Event = function (t) { this.type = t; };
global.CustomEvent = function (t, o) { this.type = t; this.detail = o && o.detail; };
global.fetch = (u, o) => { sent.fetch.push([u, o && o.body]); return Promise.resolve({ json: () => Promise.resolve({ mode: 'review' }) }); };
global.window = global; global.S = { session: { session_id: 'sidA' }, messages: [] };
global.send = () => { sent.send++; sent.sentText = msg.value; };
const { buildCard } = require(process.argv[1]);
const plan = { letter: 'Dear Lijah,\nWHAT I\'LL DO\n1. Delete 2020', details: '1. RUN - rm -rf x', steps: ['Delete 2020'] };
const out = {};
let card = buildCard(3, plan);
const btns = card.children.find(c => c.className === 'pl-buttons').children;
out.labels = btns.map(b => b.textContent); out.types = btns.map(b => b.tag);
const det = card.children.find(c => c.tag === 'details'); out.detailsOpenByDefault = !!det.open; out.summary = det.children[0].textContent;
// Edit: prefill, send nothing
btns[1].fire('click'); out.editText = msg.value; out.editSent = sent.send; out.editFetches = sent.fetch.length;
// arrows
const row = card.children.find(c => c.className === 'pl-buttons');
btns[0].focus(); let prevented = 0; row.fire('keydown', { key: 'ArrowRight', preventDefault() { prevented++; } });
out.afterRight = btns.indexOf(global.document.activeElement); row.fire('keydown', { key: 'ArrowLeft', preventDefault() {} }); out.afterLeft = btns.indexOf(global.document.activeElement);
// Stop: nothing sent
msg.value = ''; btns[2].fire('click'); out.stopSent = sent.send; out.stopFetches = sent.fetch.length; out.stopMsg = card.children.find(c => c.className === 'pl-done').textContent;
// reload: decision remembered
card = buildCard(3, plan); out.afterReloadDecided = card.className.includes('pl-decided');
// Go ahead on a fresh card (other message index)
const card2 = buildCard(5, plan); const b2 = card2.children.find(c => c.className === 'pl-buttons').children;
b2[0].fire('click');
Promise.resolve().then(() => new Promise(r => setTimeout(r, 20))).then(() => {
  out.goFetch = sent.fetch.map(f => [f[0], f[1]]).filter(f => f[0] === '/api/mode');
  out.goSent = sent.send; out.goText = sent.sentText; out.modeEvent = sent.events.map(e => e.type + ':' + (e.detail && e.detail.mode));
  console.log(JSON.stringify(out));
});
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_plan_letter_buttons_behave():
    r = subprocess.run(["node", "-e", HARNESS, str(JS)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out["labels"] == ["Go ahead", "Edit", "Stop"] and set(out["types"]) == {"button"}
    assert out["detailsOpenByDefault"] is False and out["summary"] == "Show details"
    assert out["editText"] == "Change the plan: " and out["editSent"] == 0 and out["editFetches"] == 0
    assert (out["afterRight"], out["afterLeft"]) == (1, 0)
    assert out["stopSent"] == 0 and out["stopFetches"] == 0 and "Nothing was done" in out["stopMsg"]
    assert out["afterReloadDecided"] is True
    assert [json.loads(b)["mode"] for _, b in out["goFetch"]] == ["review"]
    assert out["goSent"] == 1 and out["goText"] == "Go ahead with the plan above."
    assert out["modeEvent"] == ["work-mode-changed:review"]
