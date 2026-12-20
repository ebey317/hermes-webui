/* Plan letter card (box 6, 2026-12-20).
   In Plan mode the server saves a plain-words letter on the assistant message
   (message.plan_letter = {letter, details, steps}). This draws it under that
   message with three buttons: Go ahead / Edit / Stop. Real <button>s, so Tab and
   Enter work; Left/Right arrows move between them. Stop sends nothing. */
(function () {
  'use strict';
  var DONE_PREFIX = 'planLetterDecision:';

  function decisionKey(idx) {
    var sid = (typeof S !== 'undefined' && S && S.session && S.session.session_id) || '';
    return DONE_PREFIX + sid + ':' + idx;
  }
  function readDecision(idx) {
    try { return localStorage.getItem(decisionKey(idx)) || ''; } catch (e) { return ''; }
  }
  function saveDecision(idx, d) {
    try { localStorage.setItem(decisionKey(idx), d); } catch (e) {}
  }

  function setComposer(text) {
    var box = document.getElementById('msg');
    if (!box) return null;
    box.value = text;
    box.dispatchEvent(new Event('input', { bubbles: true }));
    return box;
  }

  function goAhead() {
    // Review mode still confirms every step, so "go ahead" is one safe tap.
    return fetch('/api/mode', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ mode: 'review' }) })
      .then(function (r) { return r.json(); })
      .catch(function () { return {}; })
      .then(function (d) {
        document.dispatchEvent(new CustomEvent('work-mode-changed', { detail: { mode: (d && d.mode) || 'review' } }));
        var box = setComposer('Go ahead with the plan above.');
        if (box && typeof window.send === 'function') window.send();
      });
  }

  function buildCard(idx, plan) {
    var card = document.createElement('div');
    card.className = 'plan-letter-card';
    card.setAttribute('role', 'group');
    card.setAttribute('aria-label', 'Plan letter: go ahead, edit, or stop');
    card.dataset.planLetterIdx = String(idx);

    var title = document.createElement('p');
    title.className = 'pl-title';
    title.textContent = 'Plan letter';
    var letter = document.createElement('pre');
    letter.className = 'pl-letter';
    letter.textContent = plan.letter || '';
    card.appendChild(title);
    card.appendChild(letter);

    if (plan.details) {
      var det = document.createElement('details');
      var sum = document.createElement('summary');
      sum.textContent = 'Show details';
      var pre = document.createElement('pre');
      pre.textContent = plan.details;
      det.appendChild(sum);
      det.appendChild(pre);
      card.appendChild(det);
    }

    var row = document.createElement('div');
    row.className = 'pl-buttons';
    var go = mk('Go ahead', 'pl-go');
    var edit = mk('Edit', 'pl-edit');
    var stop = mk('Stop', 'pl-stop');
    [go, edit, stop].forEach(function (b) { row.appendChild(b); });
    card.appendChild(row);

    var done = document.createElement('p');
    done.className = 'pl-done';
    done.hidden = true;
    done.setAttribute('aria-live', 'polite');
    card.appendChild(done);

    function decide(kind, text) {
      saveDecision(idx, kind);
      card.classList.add('pl-decided');
      done.hidden = false;
      done.textContent = text;
    }
    go.addEventListener('click', function () { decide('go', 'Going ahead. I will still confirm each step.'); goAhead(); });
    edit.addEventListener('click', function () {
      var box = setComposer('Change the plan: ');
      if (box) { box.focus(); box.setSelectionRange(box.value.length, box.value.length); }
    });
    stop.addEventListener('click', function () { decide('stop', 'Stopped. Nothing was done.'); });
    row.addEventListener('keydown', function (e) {
      if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
      var btns = Array.prototype.slice.call(row.querySelectorAll('button'));
      var at = btns.indexOf(document.activeElement);
      if (at < 0) return;
      e.preventDefault();
      btns[(at + (e.key === 'ArrowRight' ? 1 : btns.length - 1)) % btns.length].focus();
    });

    var prior = readDecision(idx);
    if (prior === 'go') decide('go', 'Going ahead. I will still confirm each step.');
    else if (prior === 'stop') decide('stop', 'Stopped. Nothing was done.');
    return card;
  }
  function mk(label, cls) {
    var b = document.createElement('button');
    b.type = 'button';
    b.className = cls;
    b.textContent = label;
    return b;
  }

  function attachAll() {
    if (typeof S === 'undefined' || !S || !Array.isArray(S.messages)) return;
    var rows = document.querySelectorAll('[data-msg-idx]');
    Array.prototype.forEach.call(rows, function (rowEl) {
      var idx = Number(rowEl.getAttribute('data-msg-idx'));
      var m = S.messages[idx];
      var plan = m && m.plan_letter;
      if (!plan || !plan.letter) return;
      // The indexed element can be a hidden source segment; the visible reply
      // lives in the turn wrapper around it, so the card goes there.
      var host = rowEl.closest('.assistant-turn') || rowEl;
      if (host.querySelector('.plan-letter-card[data-plan-letter-idx="' + idx + '"]')) return;
      host.appendChild(buildCard(idx, plan));
    });
  }

  var timer = null;
  function schedule() {
    if (timer) return;
    timer = setTimeout(function () { timer = null; try { attachAll(); } catch (e) {} }, 60);
  }
  function start() {
    var host = document.getElementById('msgInner') || document.getElementById('messages');
    if (!host) return;
    new MutationObserver(schedule).observe(host, { childList: true, subtree: true });
    schedule();
  }
  if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
    else start();
  }
  if (typeof module !== 'undefined') module.exports = { buildCard: buildCard, attachAll: attachAll };
})();
