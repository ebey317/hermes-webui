// Slash settings menu - mirrors Hermes' final menus (slash-cleanup.md item 6).
// Left/Right cycles the highlighted row's value (wraps), Up/Down moves rows,
// Enter applies, Esc closes and restores the values that were there before.
'use strict';

const SLASH_MENU_VALUES = {
  reasoning: [['off','off'],['low','low'],['medium','medium'],['high','high'],['extra high','max'],['auto','auto']],
  modes: [['plan','plan'],['review','review'],['auto','auto']],
  sttOrder: [['mimo, groq, offline','mimo,groq,offline'],['groq, mimo, offline','groq,mimo,offline'],['offline only','offline']],
  ttsVoice: [['aria','aria'],['joe','joe']],
  speed: [['0.5x','0.5'],['1x','1'],['1.5x','1.5'],['2x','2']],
  skins: [['midnight','midnight'],['paper','paper'],['ember','ember'],['forest','forest']],
  clearTargets: [['chat','chat'],['approved','approved'],['cache','cache']],
  agentActions: [['list','list'],['inspect','inspect'],['run','run']],
  providers: [['auto','auto'],['mimo','mimo'],['venice','venice'],['groq','groq'],['opencode','opencode']],
  models: [['free models (auto)','auto'],['mimo pro','mimo-pro'],['mimo flash','mimo-flash']]
}; // end values

const SLASH_MENU_DEFS = {
  reasoning: { title: ' Reasoning ', rows: [ { key: 'reasoning', label: 'Level', values: SLASH_MENU_VALUES.reasoning } ] },
  mode: { title: ' Mode ', rows: [ { key: 'mode', label: 'Mode', values: SLASH_MENU_VALUES.modes } ] },
  voice: { title: ' Voice ', rows: [ { key: 'stt', label: 'STT order', values: SLASH_MENU_VALUES.sttOrder }, { key: 'voice', label: 'TTS voice', values: SLASH_MENU_VALUES.ttsVoice }, { key: 'speed', label: 'Speed', values: SLASH_MENU_VALUES.speed } ] },
  theme: { title: ' Theme ', rows: [ { key: 'theme', label: 'Skin', values: SLASH_MENU_VALUES.skins } ] },
  model: { title: ' Model ', rows: [ { key: 'provider', label: 'Provider', values: SLASH_MENU_VALUES.providers }, { key: 'model', label: 'Model', values: SLASH_MENU_VALUES.models } ] },
  clear: { title: ' Clear ', rows: [ { key: 'clear', label: 'What', values: SLASH_MENU_VALUES.clearTargets } ] },
  agents: { title: ' Agents ', rows: [ { key: 'agents', label: 'Action', values: SLASH_MENU_VALUES.agentActions } ] }
}; // end defs

const SLASH_MENU_OPENERS = {
  reasoning: 'reasoning', 'reasoning status': 'reasoning', 'reason:': 'reasoning',
  mode: 'mode', voice: 'voice', tts: 'voice', stt: 'voice', theme: 'theme', model: 'model',
  clear: 'clear', 'clear approved': 'clear', 'clear cache': 'clear', 'clear chats': 'clear', 'clear history': 'clear',
  agents: 'agents', 'agents list': 'agents', 'agents inspect': 'agents', 'agents run': 'agents'
}; // end openers

function _mapVals(list) { return list.map(function (p) { return p[1]; }); } // end _mapVals

const SLASH_MENU_TYPED_VALUES = {
  reasoning: _mapVals(SLASH_MENU_VALUES.reasoning),
  mode: _mapVals(SLASH_MENU_VALUES.modes),
  voice: ['status', 'on', 'off', 'aria', 'joe', 'speed', 'stt'],
  theme: _mapVals(SLASH_MENU_VALUES.skins),
  model: _mapVals(SLASH_MENU_VALUES.models),
  clear: _mapVals(SLASH_MENU_VALUES.clearTargets),
  agents: _mapVals(SLASH_MENU_VALUES.agentActions)
}; // end typed values

function slashMenuCommandName(rawText) {
  const text = String(rawText || '').trim().replace(/^\//, '').toLowerCase();
  if (!text) { return null; } // end empty
  if (Object.prototype.hasOwnProperty.call(SLASH_MENU_OPENERS, text)) { return SLASH_MENU_OPENERS[text]; } // end exact
  const head = text.split(/\s+/)[0];
  return Object.prototype.hasOwnProperty.call(SLASH_MENU_OPENERS, head) ? SLASH_MENU_OPENERS[head] : null;
} // end slashMenuCommandName

function slashMenuTypedSkip(rawText, arg) {
  const name = slashMenuCommandName(rawText);
  const value = String(arg || '').trim().toLowerCase();
  if (!name || !value) { return false; } // end no arg
  const allowed = SLASH_MENU_TYPED_VALUES[name] || [];
  return allowed.indexOf(value) !== -1;
} // end slashMenuTypedSkip

class SlashMenu {
  constructor(menuName, current, onApply) {
    const def = SLASH_MENU_DEFS[menuName];
    if (!def) { throw new Error('unknown slash menu: ' + menuName); } // end guard
    this.name = menuName;
    this.title = def.title;
    this.onApply = typeof onApply === 'function' ? onApply : function () {};
    this.row = 0;
    this.closed = false;
    this.rows = def.rows.map(function (r) {
      const cur = (current && Object.prototype.hasOwnProperty.call(current, r.key)) ? current[r.key] : null;
      let idx = 0;
      for (let i = 0; i < r.values.length; i++) {
        if (cur !== null && r.values[i][1] === cur) { idx = i; } // end match
      } // end for
      return { key: r.key, label: r.label, values: r.values.map(function (p) { return [p[0], p[1]]; }), index: idx, startIndex: idx };
    });
    this._snapshot = this.rows.map(function (r) { return r.index; });
  } // end constructor

  currentValue(key) {
    const row = this.rows.filter(function (r) { return r.key === key; })[0];
    return row ? row.values[row.index][1] : null;
  } // end currentValue

  handleKey(key) {
    if (this.closed || !this.rows.length) { return; } // end closed
    const row = this.rows[this.row];
    if (key === 'down') {
      this.row = (this.row + 1) % this.rows.length;
    } else if (key === 'up') {
      this.row = (this.row - 1 + this.rows.length) % this.rows.length;
    } else if (key === 'right') {
      row.index = (row.index + 1) % row.values.length;
    } else if (key === 'left') {
      row.index = (row.index - 1 + row.values.length) % row.values.length;
    } else if (key === 'enter') {
      const vals = {};
      this.rows.forEach(function (r) { vals[r.key] = r.values[r.index][1]; });
      this.onApply(vals);
      this.closed = true;
    } else if (key === 'escape') {
      // Esc = no change: roll every row back to the value it opened with.
      const self = this;
      this.rows.forEach(function (r, i) { r.index = self._snapshot[i]; });
      this.closed = true;
    } // end key dispatch
  } // end handleKey

  renderLines() {
    const out = [];
    const currentRow = this.row;
    this.rows.forEach(function (r, i) {
      const cur = i === currentRow ? '> ' : '  ';
      const vals = r.values.map(function (p, j) {
        return j === r.index ? '[' + p[0] + ']' : ' ' + p[0] + ' ';
      }).join('  ');
      out.push([i === currentRow ? 'menu.row.sel' : 'menu.row', cur + r.label + '  ' + vals]);
    });
    out.push(['menu.hint', '  Up/Down row   Left/Right change   Enter apply   Esc cancel']);
    return out;
  } // end renderLines
} // end SlashMenu

function slashMenuFor(menuName, current, onApply) {
  return new SlashMenu(menuName, current, onApply);
} // end slashMenuFor

// DOM overlay: a small box over the composer. Keyboard only.
function mountSlashMenu(host, menu, onClose) {
  const done = typeof onClose === 'function' ? onClose : function () {};
  const box = document.createElement('div');
  box.className = 'slash-menu-overlay';
  box.setAttribute('role', 'dialog');
  box.setAttribute('aria-label', menu.title);
  host.appendChild(box);
  function paint() {
    box.innerHTML = '';
    const title = document.createElement('div');
    title.className = 'slash-menu-title';
    title.textContent = menu.title;
    box.appendChild(title);
    menu.renderLines().forEach(function (line, i) {
      const div = document.createElement('div');
      div.className = 'slash-menu-line ' + line[0];
      div.textContent = line[1];
      if (i < menu.rows.length) {
        div.addEventListener('click', function () { menu.row = i; paint(); });
      } // end click row
      box.appendChild(div);
    });
  } // end paint
  function onKey(e) {
    const map = { ArrowUp: 'up', ArrowDown: 'down', ArrowLeft: 'left', ArrowRight: 'right', Enter: 'enter', Escape: 'escape' };
    const key = map[e.key];
    if (!key) { return; } // end ignore
    e.preventDefault();
    menu.handleKey(key);
    if (menu.closed) {
      box.removeEventListener('keydown', onKey);
      if (box.parentNode) { box.parentNode.removeChild(box); } // end unmount
      done();
      return;
    } // end closed
    paint();
  } // end onKey
  box.tabIndex = 0;
  box.addEventListener('keydown', onKey);
  paint();
  box.focus();
  return box;
} // end mountSlashMenu

if (typeof module !== 'undefined' && module.exports) {
  module.exports = {
    SLASH_MENU_VALUES: SLASH_MENU_VALUES,
    SLASH_MENU_DEFS: SLASH_MENU_DEFS,
    SLASH_MENU_OPENERS: SLASH_MENU_OPENERS,
    SLASH_MENU_TYPED_VALUES: SLASH_MENU_TYPED_VALUES,
    SlashMenu: SlashMenu,
    slashMenuFor: slashMenuFor,
    slashMenuCommandName: slashMenuCommandName,
    slashMenuTypedSkip: slashMenuTypedSkip,
    mountSlashMenu: mountSlashMenu
  };
} // end exports