// Master AI brand sync: the ninja emblem follows the active theme.
// The emblem art is emerald (hue ~168). For any other theme we rotate its hue
// to the theme's accent so the logo looks native to every theme; grey themes
// (no hue) get a greyscale emblem. The "master-ai" theme is the emblem's own
// palette, so it is left untouched.
(function (root) {
  var EMBLEM_HUE = 168;

  function parseColor(v) {
    v = String(v || '').trim();
    var m = /^#([0-9a-f]{3}|[0-9a-f]{6})$/i.exec(v);
    if (m) {
      var h = m[1];
      if (h.length === 3) h = h.replace(/./g, function (c) { return c + c; });
      return [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)];
    }
    m = /^rgba?\(\s*(\d+)[\s,]+(\d+)[\s,]+(\d+)/i.exec(v);
    return m ? [+m[1], +m[2], +m[3]] : null;
  }

  function hueSat(rgb) {
    var r = rgb[0] / 255, g = rgb[1] / 255, b = rgb[2] / 255;
    var max = Math.max(r, g, b), min = Math.min(r, g, b), d = max - min;
    var l = (max + min) / 2;
    var s = d === 0 ? 0 : d / (1 - Math.abs(2 * l - 1));
    var h = 0;
    if (d !== 0) {
      if (max === r) h = 60 * (((g - b) / d) % 6);
      else if (max === g) h = 60 * ((b - r) / d + 2);
      else h = 60 * ((r - g) / d + 4);
      if (h < 0) h += 360;
    }
    return { hue: h, sat: s };
  }

  // CSS filter that recolours the emblem to `accent`; '' leaves it as drawn.
  function brandFilterForAccent(accent) {
    var rgb = parseColor(accent);
    if (!rgb) return '';
    var hs = hueSat(rgb);
    if (hs.sat < 0.15) return 'grayscale(1)';
    var delta = Math.round(hs.hue - EMBLEM_HUE);
    return delta === 0 ? '' : 'hue-rotate(' + delta + 'deg)';
  }

  function syncFavicon(filter) {
    try {
      var img = new Image();
      img.onload = function () {
        var c = document.createElement('canvas');
        c.width = c.height = 32;
        var ctx = c.getContext('2d');
        ctx.filter = filter || 'none';
        ctx.drawImage(img, 0, 0, 32, 32);
        var links = document.querySelectorAll('link[rel="icon"][sizes="32x32"], link[rel="icon"][type="image/png"]');
        var url = c.toDataURL('image/png');
        for (var i = 0; i < links.length; i++) links[i].href = url;
      };
      img.src = 'static/favicon-32.png';
    } catch (e) { /* the tab icon is cosmetic */ }
  }

  function syncBrandToSkin() {
    var de = document.documentElement;
    var skin = de.dataset.skin || 'default';
    var accent = getComputedStyle(de).getPropertyValue('--accent');
    var filter = skin === 'master-ai' ? '' : brandFilterForAccent(accent);
    if (filter) de.style.setProperty('--brand-filter', filter);
    else de.style.removeProperty('--brand-filter');
    syncFavicon(filter);
  }

  // With Sensei as the backend, hide the panels that only the bundled Hermes
  // agent can serve (CSS: html.backend-sensei ...).
  function syncBackend() {
    try {
      fetch('/api/settings').then(function (r) { return r.json(); }).then(function (d) {
        if (d && d.chat_backend === 'sensei') document.documentElement.classList.add('backend-sensei');
        document.documentElement.classList.toggle('common-ai-off', !(d && d.common_ai_available));
      }).catch(function () {});
    } catch (e) { /* cosmetic */ }
  }
  if (typeof document !== 'undefined') syncBackend();


  // Plan / Review / Auto: one button in the composer showing the current
  // mode; a click moves to the next one, like Shift+Tab in the CLI
  // (2026-12-19, Lijah: three pills took too much room). The choice lives
  // on the server (~/.master_ai_mode) so the CLI and every tab agree.
  var MODE_ORDER = ['plan', 'review', 'auto'];
  var MODE_LABEL = { plan: 'Plan', review: 'Review', auto: 'Auto' };
  var MODE_HINT = {
    plan: 'Plan: Sensei writes a plan and waits for your go-ahead',
    review: 'Review: Sensei asks before changing anything',
    auto: 'Auto: Sensei just does the work'
  };
  function nextMode(mode) {
    var i = MODE_ORDER.indexOf(mode);
    return MODE_ORDER[(i + 1) % MODE_ORDER.length];
  }
  function initModePills() {
    if (typeof document === 'undefined') return;
    var host = document.querySelector('.composer-left');
    if (!host || document.getElementById('modePills')) return;
    var wrap = document.createElement('div');
    wrap.id = 'modePills';
    wrap.className = 'mode-toggle';
    wrap.style.display = 'inline-flex';
    wrap.style.alignItems = 'center';
    wrap.style.marginRight = '6px';
    var btn = document.createElement('button');
    btn.type = 'button';
    btn.id = 'modeToggle';
    btn.className = 'mode-pill active';
    var current = 'auto';
    btn.addEventListener('click', function () { pick(nextMode(current)); });
    wrap.appendChild(btn);
    var mdl = document.createElement('span');
    mdl.id = 'modeModel';
    mdl.className = 'mode-model';
    var src = document.getElementById('composerModelLabel');
    function syncModel() { mdl.textContent = (src && src.textContent) || ''; }
    syncModel();
    if (src && window.MutationObserver) new MutationObserver(syncModel).observe(src, { childList: true, characterData: true, subtree: true });
    wrap.appendChild(mdl);
    var div = host.querySelector('.composer-divider');
    host.insertBefore(wrap, div ? div.nextSibling : host.firstChild);
    function paint(mode) {
      if (!MODE_LABEL[mode]) mode = 'auto';
      current = mode;
      btn.dataset.mode = mode;
      btn.textContent = MODE_LABEL[mode];
      btn.title = MODE_HINT[mode] + '. Click for ' + MODE_LABEL[nextMode(mode)] + '.';
      btn.setAttribute('aria-label', 'Work mode: ' + MODE_LABEL[mode] + '. Click for ' + MODE_LABEL[nextMode(mode)] + '.');
    }
    function pick(m) {
      paint(m);
      fetch('/api/mode', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ mode: m }) })
        .then(function (r) { return r.json(); }).then(function (d) { if (d && d.mode) paint(d.mode); }).catch(function () {});
    }
    document.addEventListener('work-mode-changed', function (e) { if (e && e.detail && e.detail.mode) paint(e.detail.mode); });
    paint('auto');
    fetch('/api/mode').then(function (r) { return r.json(); }).then(function (d) { paint((d && d.mode) || 'auto'); }).catch(function () { paint('auto'); });
  }
  if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', initModePills);
    else initModePills();
  }

  root.brandFilterForAccent = brandFilterForAccent;
  root.syncBrandToSkin = syncBrandToSkin;
  if (typeof module !== 'undefined' && module.exports) module.exports = { brandFilterForAccent: brandFilterForAccent };
})(typeof window !== 'undefined' ? window : globalThis);
