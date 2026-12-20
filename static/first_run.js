/* Common AI first-run (B4, 2026-12-20).
   A new person is asked two plain questions, once: what should I call you, and
   what is one thing you could use help with right now. The answer is sent as
   the first chat message so the first helpful reply comes straight away.
   Only shows while the server says the relative voice is on (GET /api/first-run),
   never over the stock setup wizard, and shows no model, key or provider. */
(function () {
  'use strict';
  var CHIPS = [
    "A letter or bill I don't understand",
    'Money is tight',
    'Finding work',
    'Something else',
  ];

  function shouldShow(st, stockWizardVisible) {
    return !!(st && st.enabled && !st.done && !stockWizardVisible);
  }
  function firstName(name) {
    return String(name || '').replace(/\s+/g, ' ').trim().slice(0, 40);
  }
  function nice(name) {
    var n = firstName(name);
    return n ? 'Nice to meet you, ' + n + '.' : 'Nice to meet you.';
  }
  function cleanAsk(text) {
    return String(text || '').replace(/\s+/g, ' ').trim().slice(0, 600);
  }

  function node(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }

  function startChat(ask) {
    var go = function () {
      var ta = document.getElementById('msg');
      if (!ta) return;
      ta.value = ask;
      ta.dispatchEvent(new Event('input', { bubbles: true }));
      setTimeout(function () {
        var b = document.getElementById('btnSend');
        if (b) b.click();
      }, 250);
    };
    try {
      var p = typeof newSession === 'function' ? newSession() : null;
      if (p && p.then) p.then(go, go); else go();
    } catch (e) { go(); }
  }

  function build() {
    var overlay = node('div', 'first-run-overlay');
    overlay.id = 'firstRunOverlay';
    overlay.setAttribute('role', 'dialog');
    overlay.setAttribute('aria-modal', 'true');
    overlay.setAttribute('aria-labelledby', 'firstRunTitle');
    var card = node('div', 'first-run-card');
    overlay.appendChild(card);
    var state = { name: '' };

    function finish(ask) {
      var body = JSON.stringify({ name: state.name, ask: ask });
      var done = function () {
        if (overlay.parentNode) overlay.parentNode.removeChild(overlay);
        if (ask) startChat(ask);
      };
      try {
        fetch('/api/first-run', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: body, credentials: 'same-origin' })
          .then(done, done);
      } catch (e) { done(); }
    }

    function stepName() {
      card.textContent = '';
      var h = node('h2', 'fr-title', "Hi. I'm glad you're here.");
      h.id = 'firstRunTitle';
      var p = node('p', 'fr-sub', "I'm on your side. What should I call you?");
      var input = node('input', 'fr-input');
      input.type = 'text';
      input.maxLength = 40;
      input.autocomplete = 'given-name';
      input.setAttribute('aria-label', 'Your name');
      var row = node('div', 'fr-row');
      var next = node('button', 'fr-primary', 'Continue');
      next.type = 'button';
      var skip = node('button', 'fr-quiet', 'Skip for now');
      skip.type = 'button';
      var go = function () { state.name = firstName(input.value); stepAsk(); };
      next.addEventListener('click', go);
      skip.addEventListener('click', function () { finish(''); });
      input.addEventListener('keydown', function (e) { if (e.key === 'Enter') { e.preventDefault(); go(); } });
      row.appendChild(next);
      row.appendChild(skip);
      [h, p, input, row].forEach(function (n) { card.appendChild(n); });
      setTimeout(function () { input.focus(); }, 0);
    }

    function stepAsk() {
      card.textContent = '';
      var h = node('h2', 'fr-title', nice(state.name));
      h.id = 'firstRunTitle';
      var p = node('p', 'fr-sub', 'What is one thing you could use help with right now?');
      var chips = node('div', 'fr-chips');
      var ta = node('textarea', 'fr-input fr-ask');
      ta.rows = 3;
      ta.maxLength = 600;
      ta.setAttribute('aria-label', 'What you could use help with');
      CHIPS.forEach(function (label) {
        var c = node('button', 'fr-chip', label);
        c.type = 'button';
        c.addEventListener('click', function () {
          ta.value = label === 'Something else' ? '' : label + '. ';
          ta.focus();
        });
        chips.appendChild(c);
      });
      var row = node('div', 'fr-row');
      var start = node('button', 'fr-primary', "Let's start");
      start.type = 'button';
      var later = node('button', 'fr-quiet', 'Not right now');
      later.type = 'button';
      var go = function () { finish(cleanAsk(ta.value)); };
      start.addEventListener('click', go);
      later.addEventListener('click', function () { finish(''); });
      ta.addEventListener('keydown', function (e) { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); go(); } });
      row.appendChild(start);
      row.appendChild(later);
      [h, p, chips, ta, row].forEach(function (n) { card.appendChild(n); });
      setTimeout(function () { ta.focus(); }, 0);
    }

    overlay.addEventListener('keydown', function (e) {
      if (e.key !== 'Tab') return;
      var f = card.querySelectorAll('input,textarea,button');
      if (!f.length) return;
      var first = f[0], last = f[f.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    });

    stepName();
    return overlay;
  }

  function stockWizardVisible() {
    var o = document.getElementById('onboardingOverlay');
    return !!(o && o.style.display && o.style.display !== 'none');
  }

  function start() {
    if (typeof fetch !== 'function') return;
    fetch('/api/first-run', { credentials: 'same-origin' })
      .then(function (r) { return r.json(); })
      .then(function (st) {
        if (!shouldShow(st, stockWizardVisible())) return;
        if (document.getElementById('firstRunOverlay')) return;
        document.body.appendChild(build());
      })
      .catch(function () {});
  }

  if (typeof document !== 'undefined' && typeof window !== 'undefined') {
    // After the page's own boot has settled, so the stock wizard has had its say.
    var later = function () { setTimeout(start, 1200); };
    if (document.readyState === 'complete') later(); else window.addEventListener('load', later);
  }
  if (typeof module !== 'undefined') module.exports = { shouldShow: shouldShow, nice: nice, cleanAsk: cleanAsk, firstName: firstName };
})();
