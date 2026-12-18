// Behaviour of the Tahuti chip against the real static/tahuti_chip.js.
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const code = fs.readFileSync(path.join(__dirname, '..', 'static', 'tahuti_chip.js'), 'utf8');
function assert(ok, msg) { if (!ok) throw new Error(msg); }

function boot(override) {
  const chip = { textContent: '', hidden: true, dataset: {}, title: '' };
  const label = { textContent: '' };
  const listeners = {};
  let source = null;
  const ctx = {
    console,
    location: { protocol: 'http:', hostname: '100.101.249.96' },
    localStorage: { getItem: key => override || null },
    document: {
      getElementById: id => id === 'tahutiVoiceChip' ? chip
        : id === 'tahutiVoiceState' ? label : null
    },
    EventSource: function (url) {
      source = this;
      this.url = url;
      this.addEventListener = (name, fn) => { listeners[name] = fn; };
      this.onerror = null;
    }
  };
  ctx.window = ctx;
  vm.createContext(ctx);
  vm.runInContext(code, ctx);
  return { ctx, chip, label, listeners, get source() { return source; } };
}

let c = boot();
assert(c.source.url === 'http://100.101.249.96:8080/events', 'default events URL');
assert(c.label.textContent === 'idle' && !c.chip.hidden, 'initial idle, visible');
assert(c.chip.dataset.state === 'idle', 'initial data state');

for (const state of ['listening', 'thinking', 'speaking', 'idle']) {
  c.listeners.voice_state({ data: JSON.stringify({ state }) });
  assert(c.label.textContent === state, `voice_state ${state}`);
  assert(c.chip.dataset.state === state, `dataset ${state}`);
}
c.listeners.voice_state({ data: JSON.stringify({ state: 'exploding' }) });
assert(c.label.textContent === 'idle', 'unknown state fails closed to idle');

c.listeners.speech_start();
assert(c.label.textContent === 'speaking', 'speech_start');
c.listeners.speech_end();
assert(c.label.textContent === 'idle', 'speech_end');
c.source.onerror();
assert(c.label.textContent === 'offline' && c.chip.title.includes('unavailable'), 'offline state');

const custom = boot('https://tailnet.example/events');
assert(custom.source.url === 'https://tailnet.example/events', 'URL override');

console.log('OK');
