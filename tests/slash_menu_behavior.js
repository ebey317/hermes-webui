// Behavior checks for static/slash_menu.js (Hermes slash-menu mirror).
'use strict';

const path = require('path');
const lib = require(path.join(__dirname, '..', 'static', 'slash_menu.js'));

let passed = 0;
const failures = [];

function check(name, cond) {
  if (cond) { passed++; return; } // end cond
  failures.push(name);
} // end check

// Right/Left cycle low -> medium -> high -> extra high -> auto -> wrap.
const menu = lib.slashMenuFor('reasoning', { reasoning: 'low' }, function () {});
check('current value starts at low', menu.currentValue('reasoning') === 'low');
const seen = [menu.currentValue('reasoning')];
for (let i = 0; i < 5; i++) {
  menu.handleKey('right');
  seen.push(menu.currentValue('reasoning'));
} // end for
check('right cycles low..auto then wraps', seen.join(',') === 'low,medium,high,max,auto,off');
menu.handleKey('left');
check('left wraps back to auto', menu.currentValue('reasoning') === 'auto');

// Enter applies and closes; Esc closes with no change.
let applied = null;
const m2 = lib.slashMenuFor('reasoning', { reasoning: 'low' }, function (vals) { applied = vals; });
m2.handleKey('right');
m2.handleKey('enter');
check('enter applies the new value', applied && applied.reasoning === 'medium');
check('enter closes the menu', m2.closed === true);

const m3 = lib.slashMenuFor('mode', { mode: 'plan' }, function () { applied = 'BAD'; });
m3.handleKey('right');
m3.handleKey('escape');
check('escape leaves the value unchanged', m3.currentValue('mode') === 'plan');
check('escape does not apply', applied !== 'BAD');
check('escape closes the menu', m3.closed === true);

// Up/Down move rows and keep each row's value.
const v = lib.slashMenuFor('voice', { stt: 'offline', voice: 'joe', speed: '1' }, function () {});
v.handleKey('down');
v.handleKey('right');
check('down moves to the next row', v.row === 1);
check('right cycles only the highlighted row', v.currentValue('voice') === 'aria');
check('other rows untouched', v.currentValue('stt') === 'offline' && v.currentValue('speed') === '1');

// Old loose command names open the right family menu.
check('agents list maps to the agents menu', lib.slashMenuCommandName('/agents list') === 'agents');
check('clear cache maps to the clear menu', lib.slashMenuCommandName('/clear cache') === 'clear');
check('reasoning status maps to reasoning', lib.slashMenuCommandName('/reasoning status') === 'reasoning');
check('unknown command maps to null', lib.slashMenuCommandName('/nope') === null);

// Typed arguments skip the menu.
check('/reasoning high skips the menu', lib.slashMenuTypedSkip('/reasoning', 'high') === true);
check('/reasoning silly opens the menu', lib.slashMenuTypedSkip('/reasoning', 'silly') === false);
check('/mode auto skips the menu', lib.slashMenuTypedSkip('/mode', 'auto') === true);

// The mirrored families are all present.
check('all seven menus exist', ['reasoning', 'mode', 'voice', 'theme', 'model', 'clear', 'agents'].every(function (n) {
  return !!lib.SLASH_MENU_DEFS[n];
}));

if (failures.length) {
  console.error('FAIL ' + failures.length + ' checks: ' + failures.join('; '));
  process.exit(1);
} // end failures
console.log('PASS ' + passed + ' checks');