/* Common AI panel — Master AI web app.
   All server strings are inserted with textContent; no HTML injection. */
(function () {
  'use strict';

  var SKILL = 'common-use-ai';
  var MODES = ['status', 'audit', 'email', 'intake', 'log'];
  var FIELDS = {
    status: [], audit: [],
    email: [{ key: 'accounts', label: 'Accounts (comma-separated)', type: 'text' },
            { key: 'limit', label: 'Messages per account', type: 'number' }],
    intake: [{ key: 'answers', label: 'Answers JSON path', type: 'text' }],
    log: [{ key: 'bucket', label: 'Bucket', type: 'text' },
          { key: 'company', label: 'Company', type: 'text' },
          { key: 'role', label: 'Role', type: 'text' },
          { key: 'url', label: 'URL (optional)', type: 'text' }]
  };

  var state = { mode: 'status', sessionId: '', busy: false, loaded: false };

  function $(id) { return document.getElementById(id); }
  function txt(id) { return (typeof t === 'function') ? t(id) : id; }
  function make(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }
  function plainError(status, data) {
    if (status === 404) return txt('common_ai_expired');
    if (status === 409) return txt('common_ai_finished');
    if (data && data.error) return String(data.error);
    return txt('common_ai_network_error');
  }

  function renderInputs() {
    var host = $('commonAiInputs');
    if (!host) return;
    while (host.firstChild) host.removeChild(host.firstChild);
    FIELDS[state.mode].forEach(function (field) {
      var row = make('label', 'common-ai-field');
      row.appendChild(make('span', 'common-ai-field-label', field.label));
      var input = make('input', 'common-ai-input');
      input.type = field.type;
      input.dataset.caiKey = field.key;
      input.autocomplete = 'off';
      input.placeholder = field.label;
      row.appendChild(input);
      host.appendChild(row);
    });
  }

  function setMode(mode) {
    if (MODES.indexOf(mode) < 0) return;
    state.mode = mode;
    document.querySelectorAll('[data-cai-mode]').forEach(function (b) {
      b.classList.toggle('active', b.dataset.caiMode === mode);
      b.setAttribute('aria-pressed', b.dataset.caiMode === mode ? 'true' : 'false');
    });
    renderInputs();
  }

  function renderState(data) {
    var host = $('commonAiResult');
    if (!host) return;
    while (host.firstChild) host.removeChild(host.firstChild);
    host.classList.remove('muted');

    if (data.aborted) {
      host.appendChild(make('div', 'common-ai-line',
        data.interrupt_reason || txt('common_ai_aborted')));
      state.sessionId = '';
      return;
    }
    if (data.current_step === '__interrupt__') {
      state.sessionId = data.session_id || state.sessionId;
      var card = make('div', 'common-ai-gate');
      card.appendChild(make('div', 'common-ai-gate-reason',
        data.interrupt_reason || txt('common_ai_approval_required')));
      var row = make('div', 'common-ai-gate-actions');
      ['approve', 'decline'].forEach(function (decision) {
        var btn = make('button', 'sm-btn common-ai-gate-btn',
          txt(decision === 'approve' ? 'common_ai_approve' : 'common_ai_decline'));
        btn.type = 'button';
        btn.dataset.caiDecision = decision;
        btn.addEventListener('click', function () { decide(decision); });
        row.appendChild(btn);
      });
      card.appendChild(row);
      host.appendChild(card);
      return;
    }
    state.sessionId = data.session_id || '';
    host.appendChild(make('div', 'common-ai-line',
      data.artifact || (data.done ? txt('common_ai_done') : txt('common_ai_step'))));
    if (data.done) loadSessions();
  }

  function showError(status, data, prefix) {
    var host = $('commonAiResult');
    if (!host) return;
    while (host.firstChild) host.removeChild(host.firstChild);
    host.classList.remove('muted');
    host.appendChild(make('div', 'common-ai-line common-ai-error',
      prefix + ': ' + plainError(status, data)));
    if (status === 404 || status === 409) state.sessionId = '';
  }

  function request(path, body, onOk) {
    if (state.busy) return;
    state.busy = true;
    document.querySelectorAll('.common-ai-busy').forEach(function (b) {
      b.disabled = true;
      b.setAttribute('aria-busy', 'true');
    });
    var opts = { method: body ? 'POST' : 'GET',
                 headers: { 'Content-Type': 'application/json' } };
    if (body) opts.body = JSON.stringify(body);
    fetch(path, opts).then(function (res) {
      return res.json().catch(function () { return {}; }).then(function (data) {
        return { status: res.status, data: data };
      });
    }).then(function (out) {
      if (!out.data || out.data.ok !== true) {
        showError(out.status, out.data, txt('common_ai_failed'));
        return;
      }
      onOk(out.data);
    }).catch(function () {
      showError(0, null, txt('common_ai_failed'));
    }).then(function () {
      state.busy = false;
      document.querySelectorAll('.common-ai-busy').forEach(function (b) {
        b.disabled = false;
        b.removeAttribute('aria-busy');
      });
    });
  }

  function run() {
    var body = { skill: SKILL, mode: state.mode };
    if (state.sessionId) body.session_id = state.sessionId;
    var home = $('commonAiHome');
    if (home && home.value.trim()) body.home = home.value.trim();
    document.querySelectorAll('[data-cai-key]').forEach(function (inp) {
      if (inp.value.trim()) body[inp.dataset.caiKey] = inp.value.trim();
    });
    request('/skills/common-use-ai/run', body, renderState);
  }

  function decide(decision) {
    if (state.busy) return;
    var payload = { skill: SKILL, session_id: state.sessionId, decision: decision };
    request('/skills/common-use-ai/decision', payload, renderState);
  }

  function loadSessions() {
    fetch('/skills/common-use-ai', { cache: 'no-store' }).then(function (res) {
      return res.json();
    }).then(function (data) {
      var host = $('commonAiSessions');
      if (!host || !data || data.ok !== true) return;
      while (host.firstChild) host.removeChild(host.firstChild);
      var list = data.sessions || [];
      if (!list.length) { host.appendChild(make('div', 'muted', txt('common_ai_none'))); return; }
      list.slice(0, 12).forEach(function (s) {
        var row = make('div', 'common-ai-session');
        row.appendChild(make('span', 'common-ai-session-id', String(s.session_id || '').slice(0, 12)));
        row.appendChild(make('span', 'common-ai-session-state',
          s.done ? txt('common_ai_done') : s.aborted ? txt('common_ai_aborted') :
          s.interrupt_reason || s.current_step || ''));
        host.appendChild(row);
      });
    }).catch(function () {
      /* sessions are non-critical; leave the last known list untouched */
    });
  }

  function init() {
    if (state.loaded) return;
    state.loaded = true;
    renderInputs();
    setMode('status');
    document.querySelectorAll('[data-cai-mode]').forEach(function (b) {
      b.addEventListener('click', function () { setMode(b.dataset.caiMode); });
    });
    var runBtn = $('commonAiRunBtn');
    if (runBtn) runBtn.addEventListener('click', run);
    var refresh = $('commonAiRefresh');
    if (refresh) refresh.addEventListener('click', loadSessions);
    if (document.getElementById('panelCommonAi') &&
        document.getElementById('panelCommonAi').classList.contains('active')) loadSessions();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }

  window.commonAi = { init: init, setMode: setMode, run: run, decide: decide,
                      renderState: renderState, loadSessions: loadSessions };
})();
