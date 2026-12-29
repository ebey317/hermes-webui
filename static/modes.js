/* Plan / Review / Auto mode pills for the Master AI WebUI.
 *
 * The operator-visible switch in the composer. State lives on the server
 * (api/mode_state.py owns the file at ~/.master_ai_mode) so the choice
 * survives a reload, a new tab, and the Sensei CLI reading the same file.
 *
 * Markup contract (asserted by tests/test_modes_switch.py):
 *   #modeSwitch          the pill group container
 *   [data-mode="plan"]   one button per mode
 *   #cmdPlan / #cmdReview / #cmdAuto   the three buttons
 *   window.modeSwitch.setMode()  change + persist
 *   window.modeSwitch.applyMode() paint without persisting
 */

(function () {
  "use strict";

  var MODES = ["plan", "review", "auto"];

  var META = {
    plan: { label: "Plan", hint: "Drafts a plan, no execution", color: "#cc0000" },
    review: { label: "Review", hint: "Confirms each action", color: "#e0a800" },
    auto: { label: "Auto", hint: "Runs without asking", color: "#2fa84f" }
  };

  var current = "auto";
  var busy = false;

  function el(tag, attrs, text) {
    var node = document.createElement(tag);
    if (attrs) {
      Object.keys(attrs).forEach(function (key) {
        node.setAttribute(key, attrs[key]);
      });
    }
    if (text) {
      node.textContent = text;
    return node;

  function injectStyles() {
    if (document.getElementById("modeSwitchStyles")) {
      return;
    var css = [
      "#modeSwitch{display:inline-flex;gap:4px;align-items:center;padding:3px;",
      "border-radius:999px;background:rgba(0,0,0,.28);border:1px solid rgba(255,255,255,.12)}",
      "#modeSwitch button{font:inherit;font-size:11px;line-height:1;letter-spacing:.04em;",
      "text-transform:uppercase;padding:5px 10px;border:0;border-radius:999px;",
      "background:transparent;color:rgba(255,255,255,.62);cursor:pointer;transition:all .12s}",
      "#modeSwitch button:hover{color:#fff}",
      "#modeSwitch button[aria-checked='true']{color:#0b0b0b;font-weight:700}",
      "#modeSwitch[data-mode='plan'] button[aria-checked='true']{background:#cc0000;color:#fff}",
      "#modeSwitch[data-mode='review'] button[aria-checked='true']{background:#e0a800}",
      "#modeSwitch[data-mode='auto'] button[aria-checked='true']{background:#2fa84f}"
    ].join("");
    document.head.appendChild(el("style", { id: "modeSwitchStyles" }, css));

  function applyMode(mode) {
    if (MODES.indexOf(mode) === -1) {
      return current;
    current = mode;
    var group = document.getElementById("modeSwitch");
    if (group) {
      group.setAttribute("data-mode", mode);
      group.setAttribute("title", META[mode].hint);
    var buttons = document.querySelectorAll("#modeSwitch button[data-mode]");
    for (var i = 0; i < buttons.length; i += 1) {
      var isOn = buttons[i].getAttribute("data-mode") === mode;
      buttons[i].setAttribute("aria-checked", isOn ? "true" : "false");
    document.documentElement.setAttribute("data-sensei-mode", mode);
    return current;

  function buildPill() {
    injectStyles();
    var group = el("div", {
      id: "modeSwitch",
      role: "radiogroup",
      "aria-label": "Sensei mode"
    MODES.forEach(function (mode) {
      var id = "cmd" + mode.charAt(0).toUpperCase() + mode.slice(1);
      var button = el("button", {
        id: id,
        type: "button",
        role: "radio",
        "data-mode": mode,
        "aria-checked": mode === current ? "true" : "false",
        title: META[mode].hint
      }, META[mode].label);
      button.addEventListener("click", function (event) {
        event.preventDefault();
        setMode(mode);
      group.appendChild(button);
    return group;

  function mount() {
    if (document.getElementById("modeSwitch")) {
      return true;
    var host = document.getElementById("modeSwitchHost");
    var pill = buildPill();
    if (host) {
      host.appendChild(pill);
    var composer = document.querySelector("form#composer, #composer, .composer");
    if (composer && composer.parentNode) {
      composer.parentNode.insertBefore(pill, composer);
    var header = document.querySelector("header, #topbar, .toolbar");
    if (header) {
      header.appendChild(pill);
    return false;

  function getMode() {
    return current;

  function setMode(mode) {
    if (busy || MODES.indexOf(mode) === -1) {
      return Promise.resolve(current);
    busy = true;
    return fetch("/api/mode", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode: mode })
    })
      .then(function (response) {
        if (!response.ok) {
          throw new Error("mode switch failed: " + response.status);
        return response.json();
      .then(function (data) {
        busy = false;
        return applyMode(data && data.mode ? data.mode : mode);
      .catch(function () {
        busy = false;
        return applyMode(mode);

  function refresh() {
    return fetch("/api/mode", { headers: { Accept: "application/json" } })
      .then(function (response) {
        return response.ok ? response.json() : null;
      .then(function (data) {
        return applyMode(data && data.mode ? data.mode : current);
      .catch(function () {
        return applyMode(current);

  function boot() {
    mount();
    applyMode(current);
    refresh();

  window.modeSwitch = {
    modes: MODES.slice(),
    getMode: getMode,
    setMode: setMode,
    applyMode: applyMode,
    refresh: refresh,
    mount: mount
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
})();