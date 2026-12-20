/* Ctrl+K command palette (web lane box 7, 2026-12-20).
   A filterable list of actions — new chat, switch model, switch mode
   (Plan/Review/Auto), open settings, focus the composer. Arrow keys move
   (wrapping), Enter runs, Escape closes and returns focus. Real <button>s
   with dialog/listbox/option roles so keyboard and screen readers work.
   textContent only: nothing from an action label is ever HTML. */
(function () {
  'use strict';
  var MODES = ['plan', 'review', 'auto'];

  function defaultActions(hooks) {
    return [
      { id: 'new-chat', label: 'New chat', hint: 'Start a fresh conversation', run: hooks.newChat },
      { id: 'switch-model', label: 'Switch model', hint: 'Open the model picker', run: hooks.toggleModelDropdown },
      { id: 'mode-plan', label: 'Switch to Plan mode', hint: 'Plan first, confirm before changes', run: function () { return hooks.setMode('plan'); } },
      { id: 'mode-review', label: 'Switch to Review mode', hint: 'Approve each step', run: function () { return hooks.setMode('review'); } },
      { id: 'mode-auto', label: 'Switch to Auto mode', hint: 'Work without per-step approval', run: function () { return hooks.setMode('auto'); } },
      { id: 'open-settings', label: 'Open settings', hint: 'Providers, models, appearance', run: hooks.toggleSettings },
      { id: 'focus-composer', label: 'Focus the message box', hint: 'Back to typing', run: hooks.focusComposer },
    ];
  }

  function filterActions(actions, query) {
    var q = String(query || '').trim().toLowerCase();
    if (!q) return actions.slice();
    return actions.filter(function (a) {
      var hay = (a.label + ' ' + (a.hint || '')).toLowerCase();
      return hay.indexOf(q) >= 0;
    });
  }

  /* Real DOM: `children` is a live HTMLCollection whose length is read-only,
     so assigning to it throws in strict mode (an empty list on first open
     used to land there, and the palette opened with no commands). Remove
     nodes one by one; only a plain-array fake page gets its array emptied. */
  function clearChildren(node) {
    if (typeof node.removeChild === 'function' && 'firstChild' in node) {
      while (node.firstChild) node.removeChild(node.firstChild);
      return;
    }
    if (Array.isArray(node.children)) node.children.length = 0;
  }

  function elementChildren(node) {
    if (Array.isArray(node.children)) return node.children.slice();
    return Array.prototype.slice.call(node.children || []);
  }

  function createPalette(env) {
    var doc = env.document;
    var actions = defaultActions(env.hooks || {});
    var lastFocus = null;
    var panel = null;
    var input = null;
    var list = null;
    var filtered = [];
    var selected = 0;

    function isOpen() { return !!panel; }

    function buildOption(action, index) {
      var btn = doc.createElement('button');
      btn.className = 'cmd-option';
      btn.type = 'button';
      btn.setAttribute('role', 'option');
      btn.setAttribute('aria-selected', index === selected ? 'true' : 'false');
      btn.id = 'cmd-opt-' + action.id;
      var labelSpan = doc.createElement('span');
      labelSpan.className = 'cmd-option-label';
      labelSpan.textContent = action.label;
      btn.appendChild(labelSpan);
      if (action.hint) {
        var hintSpan = doc.createElement('span');
        hintSpan.className = 'cmd-option-hint';
        hintSpan.textContent = action.hint;
        btn.appendChild(hintSpan);
      }
      btn.addEventListener('click', function () { run(index); });
      return btn;
    }

    function render(query) {
      filtered = filterActions(actions, query);
      selected = Math.min(selected, Math.max(0, filtered.length - 1));
      clearChildren(list);
      if (!filtered.length) {
        var empty = doc.createElement('div');
        empty.className = 'cmd-empty';
        empty.setAttribute('role', 'status');
        empty.textContent = 'No matching command';
        list.appendChild(empty);
        return;
      }
      filtered.forEach(function (action, i) {
        list.appendChild(buildOption(action, i));
      });
      syncActive();
    }

    function syncActive() {
      var options = elementChildren(list).filter(function (c) {
        return c.className === 'cmd-option';
      });
      options.forEach(function (o, i) {
        o.setAttribute('aria-selected', i === selected ? 'true' : 'false');
      });
      if (options[selected]) input.setAttribute('aria-activedescendant', options[selected].id);
      else input.removeAttribute('aria-activedescendant');
    }

    function move(delta) {
      if (!filtered.length) return;
      selected = (selected + delta + filtered.length) % filtered.length;
      syncActive();
    }

    function run(index) {
      var action = filtered[index];
      if (!action) return;
      close();
      var result = action.run(env);
      if (result && typeof result.catch === 'function') result.catch(function () {});
    }

    function onInputKey(e) {
      if (e.key === 'ArrowDown') { e.preventDefault(); move(1); return; }
      if (e.key === 'ArrowUp') { e.preventDefault(); move(-1); return; }
      if (e.key === 'Enter') { e.preventDefault(); run(selected); return; }
      if (e.key === 'Escape') { e.preventDefault(); close(); return; }
    }

    function open() {
      if (panel) return;
      lastFocus = doc.activeElement;
      panel = doc.createElement('div');
      panel.className = 'cmd-palette';
      panel.setAttribute('role', 'dialog');
      panel.setAttribute('aria-modal', 'true');
      panel.setAttribute('aria-label', 'Command palette');
      input = doc.createElement('input');
      input.className = 'cmd-input';
      input.type = 'text';
      input.setAttribute('aria-label', 'Filter commands');
      input.addEventListener('input', function () { selected = 0; render(input.value); });
      input.addEventListener('keydown', onInputKey);
      list = doc.createElement('div');
      list.className = 'cmd-list';
      list.setAttribute('role', 'listbox');
      list.setAttribute('aria-label', 'Commands');
      panel.appendChild(input);
      panel.appendChild(list);
      doc.body.appendChild(panel);
      selected = 0;
      render('');
      input.focus();
    }

    function close() {
      if (!panel) return;
      var dying = panel;
      panel = null;
      input = null;
      list = null;
      dying.remove();
      if (lastFocus && typeof lastFocus.focus === 'function') lastFocus.focus();
      lastFocus = null;
    }

    function toggle() { if (panel) close(); else open(); }

    /* Ctrl/Cmd+K decision, testable in isolation (boot.js delegates here):
       palette open -> toggle closed (even from its own input);
       closed + target is the composer #msg -> open (people type there);
       closed + any other text field -> ignore (never steal);
       closed + anything else -> open. Returns whether we acted. */
    function handleShortcut(e) {
      if (panel) { close(); return true; }
      var t = e && e.target;
      var tagName = String((t && t.tagName) || '').toUpperCase();
      var isComposer = !!(t && t.id === 'msg');
      var isText = !!(t && (tagName === 'INPUT' || tagName === 'TEXTAREA' || t.isContentEditable));
      if (!isComposer && isText) return false;
      open();
      return true;
    }

    return {
      open: open,
      close: close,
      toggle: toggle,
      isOpen: isOpen,
      handleShortcut: handleShortcut,
      get lastFocus() { return lastFocus; },
      _move: move,
      _render: render,
    };
  }

  function buildHooks() {
    function modeCall(mode) {
      return fetch('/api/mode', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ mode: mode }),
      })
        .then(function (r) { return r.json(); })
        .catch(function () { return {}; })
        .then(function (d) {
          document.dispatchEvent(new CustomEvent('work-mode-changed', { detail: { mode: (d && d.mode) || mode } }));
        });
    }
    return {
      /* Old Ctrl+K semantics kept: reuse an empty chat instead of
         cluttering the sidebar with a second blank one (#1171). */
      newChat: function () {
        if (typeof _currentSessionIsReusableEmptyChat === 'function' && _currentSessionIsReusableEmptyChat()) {
          var box = document.getElementById('msg');
          if (box) box.focus();
          return;
        }
        return Promise.resolve()
          .then(function () { return typeof newSession === 'function' ? newSession() : null; })
          .then(function () { if (typeof renderSessionList === 'function') return renderSessionList(); })
          .then(function () { if (typeof closeMobileSidebar === 'function') closeMobileSidebar(); })
          .then(function () {
            var box = document.getElementById('msg');
            if (box) box.focus();
          })
          .catch(function () {});
      },
      toggleModelDropdown: function () {
        if (typeof toggleModelDropdown === 'function') return toggleModelDropdown();
      },
      toggleSettings: function () {
        if (typeof toggleSettings === 'function') return toggleSettings();
      },
      setMode: modeCall,
      focusComposer: function () {
        var box = document.getElementById('msg');
        if (box) box.focus();
      },
    };
  }

  if (typeof document !== 'undefined' && typeof window !== 'undefined') {
    window.CommandPalette = createPalette({
      document: document,
      fetch: function (u, o) { return fetch(u, o); },
      hooks: buildHooks(),
      getElementById: function (id) { return document.getElementById(id); },
    });
  }

  if (typeof module !== 'undefined' && module.exports) {
    module.exports = {
      createPalette: createPalette,
      filterActions: filterActions,
      defaultActions: defaultActions,
      buildHooks: buildHooks,
    };
  }
})();
