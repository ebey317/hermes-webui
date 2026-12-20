"""Ctrl+K command palette (web lane box 7). Runs the real
static/command_palette.js in node against a small fake page.

Oracle: Lijah's ask — a filterable list of actions (new chat, switch model,
switch mode Plan/Review/Auto, open settings, focus the composer) with
arrow keys + Enter + Escape, real buttons/roles for keyboard and screen
readers, closes on Escape and returns focus.

Wrong behaviours caught: not filtering, arrows not moving or not wrapping,
Enter running nothing or the wrong action, Escape not closing or losing
focus, actions keeping the palette open, no-match Enter doing something,
file-less roles (missing dialog/listbox/option/aria-selected).
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "static" / "command_palette.js"

HARNESS = r"""
const fs = require('fs');
function el(tag) {
  const e = {
    tag, children: [], listeners: {}, className: '', id: '', hidden: false,
    textContent: '', type: '', value: '', _attrs: {}, style: {},
    appendChild(c) { this.children.push(c); c.parent = this; return c; },
    remove() { if (this.parent) this.parent.children = this.parent.children.filter(x => x !== this); },
    setAttribute(k, v) { this._attrs[k] = String(v); },
    getAttribute(k) { return this._attrs[k]; },
    removeAttribute(k) { delete this._attrs[k]; },
    hasAttribute(k) { return k in this._attrs; },
    addEventListener(t, f) { (this.listeners[t] = this.listeners[t] || []).push(f); },
    fire(t, ev) { (this.listeners[t] || []).forEach(f => f(ev || {})); },
    classList: {
      _s: new Set(),
      add(c) { this._s.add(c); },
      remove(c) { this._s.delete(c); },
      contains(c) { return this._s.has(c); },
    },
    focus() { global.document.activeElement = this; },
    insertBefore(c, ref) { this.children.push(c); c.parent = this; return c; },
  };
  return e;
}
const sent = { fetch: [], events: [], calls: {} };
const call = (name) => { sent.calls[name] = (sent.calls[name] || 0) + 1; };
function makeDoc() {
  const byId = {};
  const doc = {
    readyState: 'complete',
    activeElement: null,
    body: el('body'),
    createElement: (t) => el(t),
    getElementById: (id) => byId[id] || null,
    addEventListener() {},
    dispatchEvent: (e) => sent.events.push(e),
  };
  return { doc, byId };
}
const { doc, byId } = makeDoc();
global.document = doc;
global.Event = function (t) { this.type = t; };
global.CustomEvent = function (t, o) { this.type = t; this.detail = o && o.detail; };
global.fetch = (u, o) => { sent.fetch.push([u, o && o.body]); return Promise.resolve({ json: () => Promise.resolve({ mode: 'plan' }) }); };
const hooks = {
  newChat: () => call('newChat'),
  toggleModelDropdown: () => call('toggleModelDropdown'),
  toggleSettings: () => call('toggleSettings'),
  focusComposer: () => call('focusComposer'),
};
// Real DOM textContent concatenates child text; the stub must match.
const text = (n) => (n.children && n.children.length ? n.children.map(text).join(' ') : (n.textContent || ''));
const { createPalette, buildHooks } = require(process.argv[1]);
const out = {};
const settingsBtn = el('button');
doc.activeElement = settingsBtn;
const p = createPalette({
  document: doc, fetch: global.fetch,
  // Real hook for the mode contract (POST /api/mode + work-mode-changed);
  // flag stubs for the thin page-function wrappers.
  hooks: Object.assign(buildHooks(), {
    newChat: () => call('newChat'),
    toggleModelDropdown: () => call('toggleModelDropdown'),
    toggleSettings: () => call('toggleSettings'),
    focusComposer: () => call('focusComposer'),
  }),
  getElementById: (id) => byId[id] || null,
});
p.open();
const dialog = doc.body.children.find(c => c.className === 'cmd-palette');
out.dialogRole = dialog && dialog._attrs['role'];
out.ariaModal = dialog && dialog._attrs['aria-modal'];
const input = dialog.children.find(c => c.className === 'cmd-input');
out.inputAriaLabel = input._attrs['aria-label'];
out.openFocusedInput = doc.activeElement === input;
out.focusWasRemembered = p.lastFocus && p.lastFocus.tag === 'button';
const list = dialog.children.find(c => c.className === 'cmd-list');
out.listRole = list._attrs['role'];
let options = list.children.filter(c => c.className === 'cmd-option');
out.optionCount = options.length;
out.optionRoles = [...new Set(options.map(o => o._attrs['role']))];
out.optionTags = [...new Set(options.map(o => o.tag))];
out.labels = options.map(o => text(o));
out.firstSelected = options[0]._attrs['aria-selected'];
// Filter: 'mode' matches Switch model + the three mode entries.
input.value = 'mode';
input.fire('input');
options = list.children.filter(c => c.className === 'cmd-option');
out.filteredCount = options.length;
out.filteredLabels = options.map(text);
out.selectedAfterFilter = options[0]._attrs['aria-selected'];
// ArrowDown moves to the Plan entry; ArrowUp from the top wraps to the last.
input.fire('keydown', { key: 'ArrowDown', preventDefault() {} });
options = list.children.filter(c => c.className === 'cmd-option');
out.selectedAfterDown = options.findIndex(o => o._attrs['aria-selected'] === 'true');
// Enter runs the selected mode action: POST /api/mode + event + close.
input.fire('keydown', { key: 'Enter', preventDefault() {} });
out.enterFetch = sent.fetch[0];
out.isOpenAfterEnter = p.isOpen();
Promise.resolve().then(() => new Promise(r => setTimeout(r, 20))).then(() => {
  out.modeEvent = sent.events.map(e => e.type + ':' + (e.detail && e.detail.mode));
  // Reopen, filter again, and check the wrap: ArrowUp from 0 lands on the last.
  p.open();
  const pal2 = doc.body.children.find(c => c.className === 'cmd-palette');
  const input2 = pal2.children.find(c => c.className === 'cmd-input');
  const list2 = pal2.children.find(c => c.className === 'cmd-list');
  input2.value = 'mode';
  input2.fire('input');
  const opts2 = list2.children.filter(c => c.className === 'cmd-option');
  input2.fire('keydown', { key: 'ArrowUp', preventDefault() {} });
  out.selectedAfterWrap = opts2.findIndex(o => o._attrs['aria-selected'] === 'true');
  // Escape closes and returns focus to the remembered element.
  input2.fire('keydown', { key: 'Escape', preventDefault() {} });
  out.isOpenAfterEscape = p.isOpen();
  out.focusAfterEscape = doc.activeElement === settingsBtn;
  // Click runs the action and closes.
  p.open();
  const pal3 = doc.body.children.find(c => c.className === 'cmd-palette');
  const opts3 = pal3.children.find(c => c.className === 'cmd-list').children.filter(c => c.className === 'cmd-option');
  const settingsOpt = opts3.find(o => text(o).startsWith('Open settings'));
  settingsOpt.fire('click');
  out.settingsCalled = sent.calls.toggleSettings === 1;
  out.isOpenAfterClick = p.isOpen();
  // New chat through the palette.
  p.open();
  const pal4 = doc.body.children.find(c => c.className === 'cmd-palette');
  const opts4 = pal4.children.find(c => c.className === 'cmd-list').children.filter(c => c.className === 'cmd-option');
  opts4.find(o => text(o).startsWith('New chat')).fire('click');
  out.newChatCalled = sent.calls.newChat === 1;
  // No match: calm line, Enter does nothing.
  p.open();
  const pal5 = doc.body.children.find(c => c.className === 'cmd-palette');
  const input5 = pal5.children.find(c => c.className === 'cmd-input');
  const list5 = pal5.children.find(c => c.className === 'cmd-list');
  input5.value = 'zzz-nope';
  input5.fire('input');
  const empty = list5.children.find(c => c.className === 'cmd-empty');
  out.emptyText = empty && empty.textContent;
  const beforeFetches = sent.fetch.length;
  input5.fire('keydown', { key: 'Enter', preventDefault() {} });
  out.noMatchFetchAdded = sent.fetch.length - beforeFetches;
  out.stillOpenAfterNoMatchEnter = p.isOpen();
  console.log(JSON.stringify(out));
});
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_palette_behaviour():
    r = subprocess.run(["node", "-e", HARNESS, str(JS)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout.strip().splitlines()[-1])
    # Dialog, roles, focus.
    assert out["dialogRole"] == "dialog" and out["ariaModal"] == "true"
    assert out["inputAriaLabel"] == "Filter commands"
    assert out["openFocusedInput"] is True and out["focusWasRemembered"] is True
    assert out["listRole"] == "listbox"
    assert set(out["optionRoles"]) == {"option"}
    assert set(out["optionTags"]) == {"button"}
    assert out["firstSelected"] == "true"
    # The five asked-for actions are present.
    for wanted in ("New chat", "Switch model", "Switch to Plan mode",
                   "Switch to Review mode", "Switch to Auto mode",
                   "Open settings", "Focus the message box"):
        assert any(wanted in label for label in out["labels"]), (wanted, out["labels"])
    # Filtering matches labels and hints ('mode' hits Switch model and the
    # three mode entries; 'models' in the settings hint matches too).
    assert out["filteredCount"] == 5
    for wanted in ("Switch model", "Switch to Plan mode",
                   "Switch to Review mode", "Switch to Auto mode",
                   "Open settings"):
        assert any(wanted in label for label in out["filteredLabels"]), (wanted, out["filteredLabels"])
    assert all("New chat" not in label for label in out["filteredLabels"])
    assert out["selectedAfterFilter"] == "true"
    # Arrows move and wrap.
    assert out["selectedAfterDown"] == 1
    assert out["selectedAfterWrap"] == 4
    # Enter runs the selected action through the real contract.
    assert out["enterFetch"] == ["/api/mode", '{"mode":"plan"}']
    assert out["isOpenAfterEnter"] is False
    assert "work-mode-changed:plan" in out["modeEvent"]
    # Escape closes and returns focus.
    assert out["isOpenAfterEscape"] is False and out["focusAfterEscape"] is True
    # Click runs and closes; new chat reachable.
    assert out["settingsCalled"] is True and out["isOpenAfterClick"] is False
    assert out["newChatCalled"] is True
    # No match: calm line, Enter is a no-op.
    assert out["emptyText"] == "No matching command"
    assert out["noMatchFetchAdded"] == 0 and out["stillOpenAfterNoMatchEnter"] is True


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_shortcut_works_from_the_composer_text_field():
    """Ctrl+K must open the palette from the composer TEXTAREA (where people
    type), must not fire from other inputs (model search box etc.), and must
    toggle closed from the palette's own input. Old rule failed the first case:
    boot.js returned early on any text field."""
    harness = r"""
const fs = require('fs');
function el(tag) {
  const e = {
    tag, children: [], listeners: {}, className: '', id: '', hidden: false,
    textContent: '', type: '', value: '', _attrs: {}, style: {},
    appendChild(c) { this.children.push(c); c.parent = this; return c; },
    remove() { if (this.parent) this.parent.children = this.parent.children.filter(x => x !== this); },
    setAttribute(k, v) { this._attrs[k] = String(v); },
    getAttribute(k) { return this._attrs[k]; },
    removeAttribute(k) { delete this._attrs[k]; },
    hasAttribute(k) { return k in this._attrs; },
    addEventListener(t, f) { (this.listeners[t] = this.listeners[t] || []).push(f); },
    fire(t, ev) { (this.listeners[t] || []).forEach(f => f(ev || {})); },
    focus() { global.document.activeElement = this; },
  };
  return e;
}
function makeDoc() {
  const byId = {};
  const doc = {
    readyState: 'complete', activeElement: null, body: el('body'),
    createElement: (t) => el(t),
    getElementById: (id) => byId[id] || null,
    addEventListener() {}, dispatchEvent() {},
  };
  return { doc, byId };
}
const { doc, byId } = makeDoc();
global.document = doc;
const msgBox = el('textarea'); msgBox.tagName = 'TEXTAREA'; msgBox.id = 'msg'; byId.msg = msgBox;
const modelSearch = el('input'); modelSearch.tagName = 'INPUT'; modelSearch.id = 'modelSearch'; byId.modelSearch = modelSearch;
const otherArea = el('textarea'); otherArea.tagName = 'TEXTAREA'; otherArea.id = 'notes'; byId.notes = otherArea;
const { createPalette } = require(process.argv[1]);
const p = createPalette({ document: doc, fetch: () => ({}), hooks: {}, getElementById: (id) => byId[id] || null });
const out = {};
// TEXTAREA #msg: opens.
out.fromComposer = p.handleShortcut({ target: msgBox });
out.openAfterComposer = p.isOpen();
// Now focus sits in the palette's own input: Ctrl+K toggles closed.
const pal = doc.body.children.find(c => c.className === 'cmd-palette');
const palInput = pal.children.find(c => c.className === 'cmd-input');
out.fromOwnInput = p.handleShortcut({ target: palInput });
out.closedAfterOwnInput = !p.isOpen();
// INPUT elsewhere (model search): never opens, focus untouched.
out.fromOtherInput = p.handleShortcut({ target: modelSearch });
out.stayedClosedAfterOtherInput = !p.isOpen();
// Some other TEXTAREA: also not ours to steal.
out.fromOtherTextarea = p.handleShortcut({ target: otherArea });
// Neutral target (body): opens like before.
out.fromBody = p.handleShortcut({ target: doc.body });
out.openAfterBody = p.isOpen();
console.log(JSON.stringify(out));
"""
    r = subprocess.run(["node", "-e", harness, str(JS)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out["fromComposer"] is True and out["openAfterComposer"] is True
    assert out["fromOwnInput"] is True and out["closedAfterOwnInput"] is True
    assert out["fromOtherInput"] is False and out["stayedClosedAfterOtherInput"] is True
    assert out["fromOtherTextarea"] is False
    assert out["fromBody"] is True and out["openAfterBody"] is True


def test_palette_wired_and_text_only():
    index = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
    assert "static/command_palette.js" in index
    assert "static/command_palette.css" in index
    assert (ROOT / "static" / "command_palette.css").exists()
    js = JS.read_text(encoding="utf-8")
    assert "innerHTML" not in js and "insertAdjacentHTML" not in js


def test_ctrl_k_opens_the_palette_not_a_new_chat():
    boot = (ROOT / "static" / "boot.js").read_text(encoding="utf-8")
    assert "CommandPalette" in boot


REAL_DOM_HARNESS = r"""
'use strict';
// A page shaped like a real browser: `children` is a collection whose
// length has only a getter (HTMLCollection), and nodes clear through
// removeChild/firstChild. Assigning children.length throws here, as it
// does in Chrome and Firefox in strict code.
function el(tag) {
  const kids = [];
  const attrs = {};
  const e = {
    tagName: tag.toUpperCase(), className: '', id: '', textContent: '', type: '',
    style: {}, listeners: {}, parentNode: null,
    get firstChild() { return kids[0] || null; },
    get children() {
      const c = {};
      kids.forEach((k, i) => { c[i] = k; });
      Object.defineProperty(c, 'length', { get() { return kids.length; } });
      return c;
    },
    appendChild(c) { kids.push(c); c.parentNode = e; return c; },
    removeChild(c) { const i = kids.indexOf(c); if (i >= 0) kids.splice(i, 1); c.parentNode = null; return c; },
    remove() { if (e.parentNode) e.parentNode.removeChild(e); },
    setAttribute(k, v) { attrs[k] = String(v); },
    getAttribute(k) { return attrs[k]; },
    removeAttribute(k) { delete attrs[k]; },
    addEventListener(t, f) { (e.listeners[t] = e.listeners[t] || []).push(f); },
    focus() { doc.activeElement = e; },
    _kids: kids,
  };
  return e;
}
const doc = { activeElement: null, body: el('body'), createElement: (t) => el(t) };
const mod = require(process.argv[2]);
const pal = mod.createPalette({ document: doc, hooks: {} });
const out = {};
try { pal.open(); out.error = null; } catch (err) { out.error = String(err); }
const panel = doc.body._kids.find((k) => k.className === 'cmd-palette');
const list = panel && panel._kids.find((k) => k.className === 'cmd-list');
out.options = list ? list._kids.filter((k) => k.className === 'cmd-option').length : -1;
out.inputFocused = !!(panel && doc.activeElement === panel._kids.find((k) => k.className === 'cmd-input'));
// filtering re-renders over a non-empty list too
const input = panel && panel._kids.find((k) => k.className === 'cmd-input');
if (input) { input.value = 'review'; (input.listeners.input || []).forEach((f) => f({})); }
out.afterFilter = list ? list._kids.filter((k) => k.className === 'cmd-option').length : -1;
console.log(JSON.stringify(out));
"""


def test_palette_lists_its_commands_on_a_real_browser_dom(tmp_path):
    # Regression (found live on 18143, 2026-12-20): Ctrl+K opened an EMPTY box.
    # clearChildren() assigned children.length = 0 on the new empty list; a real
    # HTMLCollection's length is read-only, so strict mode threw inside open().
    # Oracle: the palette's own action list - seven commands with no filter,
    # one command for the filter "review" (only "Switch to Review mode" has it
    # in its label or hint), so re-rendering over a full list clears it.
    if not shutil.which("node"):
        pytest.skip("node not installed")
    h = tmp_path / "real_dom.js"
    h.write_text(REAL_DOM_HARNESS)
    r = subprocess.run(["node", str(h), str(JS)], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    got = json.loads(r.stdout.strip().splitlines()[-1])
    assert got["error"] is None, got
    assert got["options"] == 7, got
    assert got["inputFocused"] is True, got
    assert got["afterFilter"] == 1, got
