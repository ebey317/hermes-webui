"""Reasoning menu: each level explains itself in the menu, and the menu
works from the keyboard (2026-12-19, Lijah). Runs the real menu functions
from static/ui.js in node against a small fake page and presses keys."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parents[1] / "static" / "ui.js"

HARNESS = r"""
const fs = require('fs');
const src = fs.readFileSync(process.argv[2], 'utf8');
const start = src.indexOf('function toggleReasoningDropdown(){');
const endMark = 'function _reasoningMenuKeysOff(){';
const endAt = src.indexOf('\n}\n', src.indexOf(endMark)) + 3;
const block = src.slice(start, endAt);
const listeners = {};
function el(cls, data) {
  return { className: cls, dataset: data || {}, style: {}, children: [], textContent: '',
    _cls: new Set(cls.split(' ')), clicked: 0,
    classList: null, appendChild(c) { this.children.push(c); },
    querySelector(sel) { return sel === '.reasoning-option-hint' ? (this.children.find(c => c.className === 'reasoning-option-hint') || null) : null; },
    click() { this.clicked++; }, scrollIntoView() {} };
}
function withCls(e) { e.classList = { contains: c => e._cls.has(c), add: c => e._cls.add(c), remove: c => e._cls.delete(c), toggle: (c, on) => { if (on === undefined) on = !e._cls.has(c); on ? e._cls.add(c) : e._cls.delete(c); } }; return e; }
const levels = [['', 'Default'], ['none', 'None'], ['minimal', 'Minimal'], ['low', 'Low'], ['medium', 'Medium'], ['high', 'High'], ['xhigh', 'Extra High'], ['max', 'Max']];
const options = levels.map(([v, label]) => { const o = withCls(el('reasoning-option', { effort: v })); o.textContent = label; return o; });
const dd = withCls(el('composer-reasoning-dropdown'));
dd.querySelectorAll = sel => sel === '.reasoning-option' ? options : [];
const chip = withCls(el('chip'));
const byId = { composerReasoningDropdown: dd, composerReasoningChip: chip };
global.document = {
  getElementById: id => byId[id] || null,
  querySelector: () => null,
  createElement: () => withCls(el('')),
  addEventListener: (k, f) => { listeners[k] = f; },
  removeEventListener: (k, f) => { if (listeners[k] === f) delete listeners[k]; },
};
global.$ = id => byId[id] || null;
global.closeModelDropdown = () => {};
global._currentReasoningEffort = 'medium';
global._highlightReasoningOption = eff => options.forEach(o => o.classList.toggle('selected', o.dataset.effort === eff));
global._positionReasoningDropdown = () => {};
const run = new Function(block + '\nreturn {toggleReasoningDropdown, closeReasoningDropdown};');
const api = run();
api.toggleReasoningDropdown();
const press = k => { const ev = { key: k, preventDefault() {}, stopPropagation() {} }; if (listeners.keydown) listeners.keydown(ev); };
const active = () => options.findIndex(o => o._cls.has('kbd-active'));
const out = { open: dd._cls.has('open'), startActive: active(),
  hints: options.map(o => (o.children[1] || {}).textContent || ''),
  labels: options.map(o => (o.children[0] || {}).textContent || '') };
press('ArrowDown'); out.afterDown = active();
press('ArrowUp'); press('ArrowUp'); out.afterUpUp = active();
press('Enter'); out.clicked = options.map(o => o.clicked);
press('ArrowRight'); out.clickedRight = options.map(o => o.clicked);
press('Escape'); out.openAfterEsc = dd._cls.has('open'); out.listenerLeft = !!listeners.keydown;
console.log(JSON.stringify(out));
"""


@pytest.fixture()
def result(tmp_path):
    if not shutil.which("node"):
        pytest.skip("node not installed")
    h = tmp_path / "h.js"
    h.write_text(HARNESS)
    out = subprocess.run(["node", str(h), str(UI)], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_each_level_says_what_it_does(result):
    assert result["labels"][4] == "Medium"
    assert all(result["hints"]), result["hints"]
    assert len(set(result["hints"])) == 8


def test_arrow_keys_move_from_the_current_level(result):
    assert result["open"] is True
    assert result["startActive"] == 4          # Medium is the current level
    assert result["afterDown"] == 5            # High
    assert result["afterUpUp"] == 3            # Low


def test_enter_and_right_pick_and_escape_closes(result):
    assert result["clicked"] == [0, 0, 0, 1, 0, 0, 0, 0]       # Low picked
    assert result["clickedRight"] == [0, 0, 0, 2, 0, 0, 0, 0]
    assert result["openAfterEsc"] is False
    assert result["listenerLeft"] is False     # keys go back to the page
