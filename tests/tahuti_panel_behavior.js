// Behaviour of the real static/tahuti.js against DOM/browser stubs.
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const code = fs.readFileSync(path.join(__dirname, '..', 'static', 'tahuti.js'), 'utf8');
function assert(ok, msg) { if (!ok) throw new Error(msg); }

function el(id) {
  return {
    id,
    textContent: '', value: '', dataset: {}, children: [],
    firstChild: null, lastChild: null,
    attributes: {},
    addEventListener(name, fn) { this['on_' + name] = fn; },
    classList: { toggle(cls, on) { this[cls] = !!on; } },
    setAttribute(key, value) { this.attributes[key] = value; },
    insertBefore(node) { this.children.unshift(node); this.firstChild = node; this.lastChild = this.children[this.children.length - 1]; },
    removeChild(node) { this.children = this.children.filter(c => c !== node); },
  };
}

function boot(opts) {
  opts = opts || {};
  const ids = ['tahutiCaption', 'tahutiStateLabel', 'tahutiOrb', 'tahutiTalk',
    'tahutiMute', 'tahutiStop', 'tahutiVoice', 'tahutiHistory'];
  const els = {}; ids.forEach(id => els[id] = el(id));
  const listeners = {};
  const fetches = [];
  const audios = [];
  let recorder = null;

  class Audio {
    constructor() { this.muted = false; this.src = ''; this.played = 0; audios.push(this); }
    play() { this.played++; return Promise.resolve(); }
    pause() { this.paused = true; }
  }
  class MediaRecorder {
    constructor() { this.state = 'inactive'; recorder = this; }
    start() { this.state = 'recording'; }
    stop() { this.state = 'inactive'; if (this.onstop) this.onstop(); }
  }
  const ctx = {
    console, FormData: class { append(k, v) { this[k] = v; } }, Audio, MediaRecorder,
    Blob: class { constructor(parts, o) { this.parts = parts; this.type = o && o.type; } },
    EventSource: function (url) {
      this.url = url;
      this.addEventListener = (name, fn) => { listeners[name] = fn; };
      this.onerror = null;
    },
    fetch: (url, init) => {
      fetches.push({ url, init });
      return Promise.resolve({
        ok: true,
        json: () => Promise.resolve({ transcript: 'open the inbox', goal_id: 'g'.repeat(32) }),
      });
    },
    navigator: {
      // Thenable that resolves synchronously, so the test can inspect state
      // immediately after the pointer event.
      mediaDevices: { getUserMedia: () => ({
        then(fn) { fn({ id: 'stream' }); return { catch() {} }; }
      }) },
    },
    localStorage: { getItem: () => null, setItem: () => {} },
    location: { protocol: 'http:', hostname: '100.101.249.96' },
    document: {
      readyState: 'complete',
      getElementById: id => els[id] || null,
      createElement: () => el('li'),
      addEventListener: (name, fn) => { listeners['doc:' + name] = fn; },
    },
  };
  ctx.window = ctx;
  vm.createContext(ctx);
  vm.runInContext(code, ctx);
  return { ctx, els, fetches, audios, listeners, get recorder() { return recorder; } };
}

let c = boot();
assert(c.els.tahutiOrb.dataset.state === 'idle', 'initial idle orb');
assert(c.els.tahutiCaption.textContent.includes('Hold to talk'), 'initial prompt');

c.ctx.TahutiPanel.setState('listening');
assert(c.els.tahutiOrb.dataset.state === 'listening', 'listening orb');
assert(c.els.tahutiStateLabel.textContent === 'Tahuti: listening', 'state label');
c.ctx.TahutiPanel.setState('thinking');
assert(c.els.tahutiOrb.dataset.state === 'thinking', 'thinking orb');

c.ctx.TahutiPanel.applyEvent({ caption: 'On it', answer: 'Done.', goal_id: 'a'.repeat(32) });
assert(c.els.tahutiCaption.textContent === 'Done.', 'answer becomes caption');
assert(c.els.tahutiHistory.children.length === 1, 'history row added');
assert(c.audios[0].src === '/api/tahuti/audio/' + 'a'.repeat(32), 'browser plays same-origin mp3');
assert(c.audios[0].played === 1, 'audio played in browser');

c.ctx.TahutiPanel.toggleMute();
assert(c.audios[0].muted === true, 'mute applies to browser audio');
assert(c.els.tahutiMute.attributes['aria-pressed'] === 'true', 'mute button state');
c.ctx.TahutiPanel.stopAll();
assert(c.audios[0].paused === true, 'stop pauses audio');

c.els.tahutiTalk.on_pointerdown();
assert(c.recorder && c.recorder.state === 'recording', 'hold starts mic');
c.els.tahutiTalk.on_pointerup();
assert(c.fetches.length === 1, 'take uploaded once');
assert(c.fetches[0].url === '/api/tahuti/listen', 'same-origin listen endpoint');
assert(c.fetches[0].init.body.audio, 'audio posted');

listeners = c.listeners;
c.listeners['doc:keydown']({ code: 'Space', repeat: false, target: { tagName: 'BODY' }, preventDefault() {} });
assert(c.recorder.state === 'recording', 'space starts mic');
c.listeners['doc:keyup']({ code: 'Space' });
assert(c.fetches.length === 2, 'space release completes take');

assert(c.ctx.TahutiPanel.bridgeUrl('/events') === '/api/tahuti/events', 'same-origin events');
assert(!('tahutiToken' in c.els), 'no key input in the page');

console.log('OK');
