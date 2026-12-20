// Plan Checklist Panel - floating, collapsible checklist over the chat.
// Renders the shared todo store (S.todos / S.todoStateMeta) with live check
// marks. Modeled on outline.js: chat-view-only gating, dynamic toggle button,
// hash short-circuit, session-scoped staleness guards.

'use strict';

(function() { // checklist module open

let _checklistSid = null;
let _checklistOpen = false;
let _checklistCollapsed = false;
let _checklistRafId = 0;
let _checklistLastHash = null;
let _checklistResizeObserver = null;
let _checklistMainObserver = null;
let _checklistRenderHooked = false;
let _checklistMsgHooked = false;

const LS_COLLAPSED_KEY = 'master-ai-plan-checklist-collapsed';

function _currentSid() {
  return (S && S.session && S.session.session_id) || null;
} // end _currentSid

function _loadCollapsed() {
  try {
    return localStorage.getItem(LS_COLLAPSED_KEY) === '1';
  } catch (e) {
    return false;
  } // end catch
} // end _loadCollapsed

function _saveCollapsed(v) {
  try {
    if (v) localStorage.setItem(LS_COLLAPSED_KEY, '1');
    else localStorage.removeItem(LS_COLLAPSED_KEY);
  } catch (e) {
    // localStorage unavailable; collapse state just is not persisted.
  } // end catch
} // end _saveCollapsed

// Chat transcript view only; phone widths render as a bottom sheet (see
// checklist.css). Never shown with an explicit opt-out.
function _checklistAllowed() {
  if (window._showPlanChecklist === false) return false;
  const panel = (typeof _currentPanel === 'undefined') ? 'chat' : (_currentPanel || 'chat');
  return panel === 'chat' || panel === 'todos';
} // end _checklistAllowed

// Explicit signal wins; legacy reverse-scan only when no signal was seen.
function _currentTodos() {
  if (S && S.todoStateMeta) return Array.isArray(S.todos) ? S.todos : [];
  if (typeof _legacyTodosFromMessages === 'function') return _legacyTodosFromMessages();
  return (S && Array.isArray(S.todos)) ? S.todos : [];
} // end _currentTodos

function _esc(str) {
  if (typeof esc === 'function') return esc(str);
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
} // end _esc

function _rowsHtml(todos) {
  if (typeof renderTodoRows === 'function') {
    return renderTodoRows(todos, { metadata: false });
  } // end if
  const out = [];
  for (let i = 0; i < todos.length; i++) {
    const td = todos[i];
    const status = String((td && td.status) || 'pending');
    const content = _esc((td && (td.content != null ? td.content : td.text)) || '');
    const done = status === 'completed' ? 'line-through;opacity:.5' : '';
    const mark = status === 'completed' ? '\u2713'
      : (status === 'in_progress' ? '\u25cf'
      : (status === 'cancelled' ? '\u2759' : '\u25a1'));
    out.push('<div class="checklist-row"><span class="checklist-mark" data-status="' +
      _esc(status) + '">' + mark + '</span><span class="checklist-text" style="' +
      done + '">' + content + '</span></div>');
  } // end for
  return out.join('');
} // end _rowsHtml

function _countLabel(todos) {
  let done = 0;
  for (let i = 0; i < todos.length; i++) {
    const st = String((todos[i] && todos[i].status) || '');
    if (st === 'completed' || st === 'cancelled') done++;
  } // end for
  return done + '/' + todos.length;
} // end _countLabel

// Builds the toggle button once (no index.html markup required).
function _ensureToggle() {
  let btn = document.getElementById('checklistToggleBtn');
  if (btn) return btn;
  const host = document.querySelector('.messages-shell') || document.body;
  if (!host) return null;
  btn = document.createElement('button');
  btn.id = 'checklistToggleBtn';
  btn.type = 'button';
  btn.hidden = true;
  btn.title = 'Plan checklist';
  btn.setAttribute('aria-label', 'Toggle plan checklist');
  btn.setAttribute('aria-controls', 'checklistPanelWrapper');
  btn.innerHTML = '&#10003;';
  btn.addEventListener('click', function() { toggleChecklistPanel(); });
  host.appendChild(btn);
  return btn;
} // end _ensureToggle

function _ensureWrapper() {
  let wrap = document.getElementById('checklistPanelWrapper');
  if (wrap) return wrap;
  wrap = document.createElement('div');
  wrap.id = 'checklistPanelWrapper';
  wrap.hidden = true;
  wrap.setAttribute('role', 'region');
  wrap.setAttribute('aria-label', 'Plan checklist');
  wrap.innerHTML =
    '<div class="checklist-header">' +
      '<button class="checklist-collapse-btn" type="button" aria-label="Collapse checklist">&#9662;</button>' +
      '<span class="checklist-title">Plan</span>' +
      '<span class="checklist-count" id="checklistCount"></span>' +
      '<button class="checklist-close-btn" type="button" aria-label="Close checklist">&#215;</button>' +
    '</div>' +
    '<div id="checklistPanel"></div>';
  // Docked above the message box (not a floating card): Lijah 2026-12-19.
  const dock = document.getElementById('composerWrap');
  if (dock) { dock.insertBefore(wrap, dock.firstChild); } else { document.body.appendChild(wrap); }
  wrap.querySelector('.checklist-collapse-btn').addEventListener('click', function() {
    _setCollapsed(!_checklistCollapsed);
  }); // end collapse-btn listener
  wrap.querySelector('.checklist-close-btn').addEventListener('click', function() {
    toggleChecklistPanel();
  }); // end close-btn listener
  return wrap;
} // end _ensureWrapper

function _setCollapsed(collapsed) {
  _checklistCollapsed = !!collapsed;
  _saveCollapsed(_checklistCollapsed);
  _applyCollapsedClass();
} // end _setCollapsed

function _applyCollapsedClass() {
  const wrap = document.getElementById('checklistPanelWrapper');
  if (!wrap) return;
  wrap.classList.toggle('is-collapsed', _checklistCollapsed);
  const btn = wrap.querySelector('.checklist-collapse-btn');
  if (btn) {
    btn.innerHTML = _checklistCollapsed ? '&#9656;' : '&#9662;';
    btn.setAttribute('aria-label', _checklistCollapsed ? 'Expand checklist' : 'Collapse checklist');
  } // end if btn
} // end _applyCollapsedClass

// Repaint body + count. Safe to call every frame: hash short-circuits.
function _renderChecklist() {
  const wrap = _ensureWrapper();
  const btn = _ensureToggle();
  if (!wrap || !btn) return;

  const allowed = _checklistAllowed();
  const todos = _currentTodos();
  const sid = _currentSid();

  if (!allowed) {
    btn.hidden = true;
    wrap.hidden = true;
    _checklistOpen = false;
    return;
  } // end if not allowed

  // Toggle only exists while there is a plan to show (or the panel is open).
  btn.hidden = !(todos.length > 0 || _checklistOpen);

  // The panel body only shows when it is open; the wrapper stays hidden otherwise.
  wrap.hidden = !_checklistOpen;
  _applyCollapsedClass();

  // Session changed -> drop the hash so a same-shaped list repaints.
  if (sid !== _checklistSid) {
    _checklistSid = sid;
    _checklistLastHash = null;
  } // end if session changed

  const countEl = document.getElementById('checklistCount');
  if (countEl) countEl.textContent = todos.length ? _countLabel(todos) : '';

  const panel = document.getElementById('checklistPanel');
  if (!panel) return;

  if (!todos.length) {
    if (_checklistLastHash === '__empty__') return;
    _checklistLastHash = '__empty__';
    panel.innerHTML = (typeof renderTodoEmptyState === 'function')
      ? renderTodoEmptyState({ centered: true })
      : '<div class="checklist-empty">No active plan in this session.</div>';
    return;
  } // end if empty

  let hash = null;
  if (typeof _todosHash === 'function') hash = _todosHash(todos);
  if (hash !== null && hash === _checklistLastHash) return;
  _checklistLastHash = hash;

  panel.innerHTML = _rowsHtml(todos);
} // end _renderChecklist

// Coalesce repaint bursts into one animation frame.
function _queueChecklistRender() {
  if (_checklistRafId) return;
  if (typeof requestAnimationFrame !== 'function') {
    _renderChecklist();
  } // end if no rAF
  _checklistRafId = requestAnimationFrame(function() {
    _checklistRafId = 0;
    _renderChecklist();
  }); // end rAF callback
} // end _queueChecklistRender

function _hookScheduleTodosRefresh() {
  if (_checklistRenderHooked) return;
  const orig = window.scheduleTodosRefresh;
  if (typeof orig !== 'function') {
    if (!window.__checklistHookPending) {
      window.__checklistHookPending = true;
      document.addEventListener('DOMContentLoaded', _hookScheduleTodosRefresh, { once: true });
    } // end if pending
  } // end if no orig
  _checklistRenderHooked = true;
  window.__checklistHookPending = false;
  window.scheduleTodosRefresh = function() {
    const result = orig.apply(this, arguments);
    _queueChecklistRender();
    return result;
  }; // end wrapped scheduleTodosRefresh
} // end _hookScheduleTodosRefresh

// Session switches settle through renderMessages (same hook outline.js uses).
function _hookRenderMessages() {
  if (_checklistMsgHooked) return;
  const orig = window.renderMessages;
  if (typeof orig !== 'function') {
    if (!window.__checklistMsgPending) {
      window.__checklistMsgPending = true;
      document.addEventListener('DOMContentLoaded', _hookRenderMessages, { once: true });
    } // end if pending
  } // end if no orig
  _checklistMsgHooked = true;
  window.__checklistMsgPending = false;
  window.renderMessages = function() {
    const result = orig.apply(this, arguments);
    _queueChecklistRender();
    return result;
  }; // end wrapped renderMessages
} // end _hookRenderMessages

function toggleChecklistPanel() {
  if (!_checklistAllowed()) return;
  _checklistOpen = !_checklistOpen;
  _renderChecklist();
} // end toggleChecklistPanel

// Public API.
window.toggleChecklistPanel = toggleChecklistPanel;
window.applyPlanChecklistPreference = function() { _renderChecklist(); };

document.addEventListener('DOMContentLoaded', function() {
  _checklistCollapsed = _loadCollapsed();
  _hookScheduleTodosRefresh();
  _hookRenderMessages();
  _ensureToggle();
  _ensureWrapper();

  // Repaint when the workspace (right) panel resizes (offset changes).
  const rightPanel = document.querySelector('.rightpanel');
  if (rightPanel && typeof ResizeObserver !== 'undefined' && !_checklistResizeObserver) {
    _checklistResizeObserver = new ResizeObserver(_queueChecklistRender);
    _checklistResizeObserver.observe(rightPanel);
  } // end if rightPanel

  // Re-gate when the active main panel changes (chat <-> settings/tasks/...).
  const mainEl = document.querySelector('main.main');
  if (mainEl && typeof MutationObserver !== 'undefined' && !_checklistMainObserver) {
    _checklistMainObserver = new MutationObserver(_queueChecklistRender);
    _checklistMainObserver.observe(mainEl, {
      attributes: true,
      attributeFilter: ['class']
    }); // end observe options
  } // end if mainEl

  _queueChecklistRender();

  window.addEventListener('resize', _queueChecklistRender);
}); // end DOMContentLoaded

})(); // end checklist module