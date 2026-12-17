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

  root.brandFilterForAccent = brandFilterForAccent;
  root.syncBrandToSkin = syncBrandToSkin;
  if (typeof module !== 'undefined' && module.exports) module.exports = { brandFilterForAccent: brandFilterForAccent };
})(typeof window !== 'undefined' ? window : globalThis);
