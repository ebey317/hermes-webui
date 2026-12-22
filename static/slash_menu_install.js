// Composer wiring for the slash settings menu (PROGRESS Sensei box 5).
// Loaded after slash_menu.js. Opens the menu when a menu-family command is
// typed on its own (no typed value), instead of sending it to the agent.
'use strict';

function slashMenuStateSnapshot() {
  const state = (typeof window !== 'undefined' && window.__SLASH_MENU_STATE__) || {};
  function stored(key, fallback) {
    try {
      if (typeof localStorage !== 'undefined') {
        const v = localStorage.getItem(key);
        if (v) { return v; } // end found
      } // end has storage
    } catch (_e) { /* storage blocked */ } // end try
    return fallback;
  } // end stored
  return {
    reasoning: state.reasoning || stored('master-ai-reasoning', 'auto'),
    mode: state.mode || stored('master-ai-mode', 'plan'),
    stt: state.stt || stored('master-ai-stt-order', 'mimo,groq,offline'),
    voice: state.voice || stored('master-ai-voice', 'aria'),
    speed: state.speed || stored('master-ai-speed', '1'),
    theme: state.theme || stored('master-ai-skin', 'midnight'),
    provider: state.provider || stored('master-ai-provider', 'auto'),
    model: state.model || stored('master-ai-model', 'auto'),
    clear: 'chat',
    agents: 'list',
  };
} // end slashMenuStateSnapshot

function slashMenuApplyValues(vals) {
  if (typeof window !== 'undefined' && typeof window.__slashMenuApply === 'function') {
    window.__slashMenuApply(vals);
    return;
  } // end app hook
  try {
    if (typeof localStorage !== 'undefined') {
      if (vals.reasoning) { localStorage.setItem('master-ai-reasoning', vals.reasoning); } // end reasoning
      if (vals.mode) { localStorage.setItem('master-ai-mode', vals.mode); } // end mode
      if (vals.stt) { localStorage.setItem('master-ai-stt-order', vals.stt); } // end stt
      if (vals.voice) { localStorage.setItem('master-ai-voice', vals.voice); } // end voice
      if (vals.speed) { localStorage.setItem('master-ai-speed', vals.speed); } // end speed
      if (vals.theme) { localStorage.setItem('master-ai-skin', vals.theme); } // end theme
      if (vals.provider) { localStorage.setItem('master-ai-provider', vals.provider); } // end provider
      if (vals.model) { localStorage.setItem('master-ai-model', vals.model); } // end model
    } // end has storage
  } catch (_e) { /* storage blocked */ } // end try
  if (typeof window !== 'undefined') {
    window.dispatchEvent(new CustomEvent('slash-menu-apply', { detail: vals }));
  } // end notify
} // end slashMenuApplyValues

function openSlashMenuForText(rawText, host) {
  const name = slashMenuCommandName(rawText);
  if (!name) { return false; } // end not ours
  const arg = String(rawText || '').replace(/^\//, '').split(/\s+/).slice(1).join(' ').trim();
  if (slashMenuTypedSkip(rawText, arg)) { return false; } // end typed value wins
  const menu = slashMenuFor(name, slashMenuStateSnapshot(), slashMenuApplyValues);
  mountSlashMenu(host || document.body, menu);
  return true;
} // end openSlashMenuForText

function installSlashMenuComposerHook() {
  const ta = document.getElementById('msg');
  if (!ta || ta.__slashMenuHooked) { return; } // end guard
  ta.__slashMenuHooked = true;
  ta.addEventListener('keydown', function (e) {
    if (e.key !== 'Enter' || e.shiftKey || e.isComposing) { return; } // end not a send
    const text = String(ta.value || '').trim();
    if (!text || text.indexOf('\n') !== -1) { return; } // end not one command
    const name = slashMenuCommandName(text);
    if (!name) { return; } // end not ours
    const arg = text.replace(/^\//, '').split(/\s+/).slice(1).join(' ').trim();
    if (slashMenuTypedSkip(text, arg)) { return; } // end typed value wins
    e.preventDefault();
    e.stopPropagation();
    openSlashMenuForText(text, document.getElementById('composerWrap') || document.body);
  }, true);
} // end installSlashMenuComposerHook

if (typeof document !== 'undefined') {
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', installSlashMenuComposerHook);
  } else {
    installSlashMenuComposerHook();
  } // end ready
} // end browser

if (typeof module !== 'undefined' && module.exports) {
  module.exports = {
    slashMenuStateSnapshot: slashMenuStateSnapshot,
    slashMenuApplyValues: slashMenuApplyValues,
    openSlashMenuForText: openSlashMenuForText,
    installSlashMenuComposerHook: installSlashMenuComposerHook,
  };
} // end exports