// Provider key area for the model picker: lists each provider with its
// models and a key state (key saved NAME ONLY / no key saved / no balance)
// and one masked password-type box that sends a key to the server ONCE.
// The value is never stored in the DOM, never echoed back, never logged.
'use strict';
(function() { // provider_keys module open

const ENDPOINT = '/api/providers';
let _rows = [];
let _loading = false;

function _esc(s) {
  return String(s == null ? '' : s)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;')
    .replace(/>/g, '&gt;').replace(/"/g, '&quot;');
} // end _esc

// Real /api/providers rows use "id"; accept "provider_id" too.
function _pid(p) {
  return String((p && (p.id || p.provider_id)) || '').trim();
} // end _pid

// Real payload uses "display_name"; accept legacy "label" / "name" too.
function _pname(p) {
  return String((p && (p.display_name || p.label || p.name)) || _pid(p));
} // end _pname

// Prefix-only mask. Never shows the tail of a secret-shaped string.
function _maskKey(key) {
  const s = String(key == null ? '' : key).trim();
  if (!s) {
    return '';
  } // end empty
  if (s.length <= 4) {
    return '****';
  } // end short
  return s.slice(0, 3) + '****';
} // end _maskKey

// A key NAME is a name (GROQ_API_KEY). Anything value-shaped is masked.
function _safeKeyName(name) {
  const raw = String(name == null ? '' : name).trim();
  if (!raw) {
    return 'KEY';
  } // end empty
  if (raw.length > 40 || /\s/.test(raw)) {
    return _esc(_maskKey(raw));
  } // end value shaped
  return _esc(raw);
} // end _safeKeyName

// "no balance" when Sensei reports it (flag or a balance-shaped error).
function _noBalance(p) {
  if (!p) {
    return false;
  } // end no row
  if (p.no_balance) {
    return true;
  } // end flag
  return /balance|credit|quota|exhaust/i.test(String(p.auth_error || ''));
} // end _noBalance

// State label only. Never the key text, never a prefix of it.
function _stateLabel(p) {
  if (_noBalance(p)) {
    return 'no balance';
  } // end no balance
  if (p && p.has_key) {
    const kn = p.key_name || (p.key_source && p.key_source !== 'none' ? p.key_source : 'KEY');
    return 'key saved (' + _safeKeyName(kn) + ')';
  } // end has key
  return 'no key saved';
} // end _stateLabel

function _modelsLine(p) {
  const models = Array.isArray(p && p.models) ? p.models : [];
  if (!models.length) {
    return 'no models listed';
  } // end none
  return models.map(function(m) {
    return _esc(typeof m === 'string' ? m : ((m && (m.label || m.id)) || ''));
  }).join(', ');
} // end _modelsLine

function _rowHtml(p) {
  const pid = _esc(_pid(p));
  return '<div class="pk-row" data-provider="' + pid + '">' +
    '<div class="pk-head"><span class="pk-name">' + _esc(_pname(p)) + '</span>' +
    '<span class="pk-state">' + _stateLabel(p) + '</span></div>' +
    '<div class="pk-models">' + _modelsLine(p) + '</div>' +
    '<div class="pk-save">' +
    '<input class="pk-key provider-key" type="password" autocomplete="off" ' +
    'aria-label="API key for ' + pid + '" placeholder="paste key">' +
    '<button class="pk-save-btn" type="button">Save key</button>' +
    '</div></div>'; // end row
} // end _rowHtml

function _render() {
  const host = document.getElementById('providerKeysPanel');
  if (!host) {
    return;
  } // end no host
  if (!_rows.length) {
    host.innerHTML = '<div class="pk-empty">No providers loaded.</div>';
  } // end empty
  host.innerHTML = _rows.map(_rowHtml).join('');
  Array.prototype.forEach.call(host.querySelectorAll('.pk-save-btn'), function(btn) {
    btn.addEventListener('click', function() { _saveFrom(btn); });
  }); // end wire
} // end _render

// One-shot POST: the value goes to the server, the box clears, and the only
// thing we ever show afterwards is the saved/unsaved state.
function _saveFrom(btn) {
  const row = btn.closest('.pk-row');
  const input = row && row.querySelector('.pk-key');
  const pid = row && row.getAttribute('data-provider');
  const value = input ? input.value : '';
  if (!pid || !value) {
  } // end nothing
  input.value = '';
  btn.disabled = true;
  fetch(ENDPOINT, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ provider_id: pid, api_key: value })
  }).then(function(r) { return r.ok ? r.json() : Promise.reject(new Error('HTTP ' + r.status)); })
    .then(function() {
      const rec = _rows.filter(function(p) { return _pid(p) === pid; })[0];
      if (rec) {
        rec.has_key = true;
        rec.key_name = rec.key_name || 'KEY';
      } // end rec
      _render();
    })
    .catch(function() { btn.disabled = false; });
} // end _saveFrom

function load() {
  if (_loading) {
  } // end in flight
  _loading = true;
  fetch(ENDPOINT)
    .then(function(r) { return r.ok ? r.json() : Promise.reject(new Error('HTTP ' + r.status)); })
    .then(function(data) {
      _rows = Array.isArray(data && data.providers) ? data.providers : [];
      _render();
    })
    .catch(function() {
      _rows = [];
      _render();
    })
    .then(function() { _loading = false; });
} // end load

// Public API.
window.ProviderKeys = {
  load: load,
  _stateLabel: _stateLabel,
  _rowHtml: _rowHtml,
  _maskKey: _maskKey,
  _pid: _pid
}; // end public api
document.addEventListener('DOMContentLoaded', function() {
  const panel = document.getElementById('providerKeysPanel');
  if (panel) {
    load();
  } // end panel
}); // end DOMContentLoaded
})(); // provider_keys module close