/* Today's briefs: morning / midday / evening cards on the home screen.
   Text only (textContent); the server already dropped unsafe links. */
(function () {
  'use strict';
  var LABEL = { morning: 'Morning', midday: 'Midday', evening: 'Evening' };
  function make(tag, cls, text) {
    var el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text) el.textContent = text;
    return el;
  }
  function render(data) {
    var host = document.getElementById('emptyState');
    if (!host || !data || !data.briefs || !data.briefs.length) return;
    var old = document.getElementById('todayBriefs');
    if (old) old.remove();
    var wrap = make('div', 'today-briefs');
    wrap.id = 'todayBriefs';
    wrap.appendChild(make('div', 'today-title', 'Today'));
    data.briefs.forEach(function (b) {
      var card = make('div', 'today-card today-' + b.kind);
      card.appendChild(make('div', 'today-kind', LABEL[b.kind] || b.kind));
      if (b.headline) card.appendChild(make('div', 'today-headline', b.headline));
      b.items.forEach(function (it) {
        var row = make('div', 'today-item');
        if (it.link) {
          var a = make('a', 'today-link', it.text);
          a.href = it.link;
          if (/^https?:/i.test(it.link)) { a.target = '_blank'; a.rel = 'noopener noreferrer'; }
          row.appendChild(a);
        } else {
          row.textContent = it.text;
        }
        card.appendChild(row);
      });
      wrap.appendChild(card);
    });
    var grid = host.querySelector('.suggestion-grid');
    host.insertBefore(wrap, grid || null);
  }
  function load() {
    fetch('/api/briefs/today').then(function (r) { return r.json(); }).then(render).catch(function () {});
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', load);
  else load();
  window.TodayBriefs = { reload: load };
})();
