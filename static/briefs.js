/* Today's briefs: morning / midday / evening cards on the home screen.
   Text only (textContent); the server already dropped unsafe links and
   caps every string. file:// sources stay plain text, never anchors. */
(function () {
  'use strict';
  var LABEL = { morning: 'Morning', midday: 'Midday', evening: 'Evening' };
  var COLLAPSED_ITEMS = 3;
  function make(tag, cls, text) {
    var el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text) el.textContent = text;
    return el;
  }
  function makeItem(it) {
    var row = make('div', 'today-item');
    var link = it && it.link ? String(it.link) : '';
    if (/^https?:/i.test(link)) {
      var a = make('a', 'today-link', it.text);
      a.href = link;
      a.target = '_blank';
      a.rel = 'noopener noreferrer';
      row.appendChild(a);
    } else {
      /* file:// and anything else: text only, never a clickable link. */
      row.textContent = it.text;
    }
    if (it && it.source) row.appendChild(make('span', 'today-source', it.source));
    return row;
  }
  function render(data) {
    var host = document.getElementById('emptyState');
    if (!host || !data || !data.briefs) return;
    var old = document.getElementById('todayBriefs');
    if (old) old.remove();
    var wrap = make('div', 'today-briefs');
    wrap.id = 'todayBriefs';
    wrap.appendChild(make('div', 'today-title', 'Today'));
    if (!data.briefs.length) {
      wrap.appendChild(make('div', 'today-empty', 'No brief yet today.'));
      host.insertBefore(wrap, host.querySelector('.suggestion-grid'));
      return;
    }
    data.briefs.forEach(function (b) {
      var card = make('div', 'today-card today-' + b.kind);
      card.appendChild(make('div', 'today-kind', LABEL[b.kind] || b.kind));
      if (b.headline) card.appendChild(make('div', 'today-headline', b.headline));
      var rows = (b.items || []).map(makeItem);
      rows.forEach(function (row, i) {
        if (i >= COLLAPSED_ITEMS) row.style.display = 'none';
        card.appendChild(row);
      });
      if (rows.length > COLLAPSED_ITEMS) {
        var open = false;
        var btn = make('button', 'today-more', 'Show full brief');
        btn.type = 'button';
        btn.addEventListener('click', function () {
          open = !open;
          rows.forEach(function (row, i) {
            if (i >= COLLAPSED_ITEMS) row.style.display = open ? '' : 'none';
          });
          btn.textContent = open ? 'Show less' : 'Show full brief';
        });
        card.appendChild(btn);
      }
      wrap.appendChild(card);
    });
    host.insertBefore(wrap, host.querySelector('.suggestion-grid'));
  }
  function load() {
    try {
      fetch('/api/briefs/today')
        .then(function (r) { return r.json(); })
        .then(render)
        .catch(function () {});
    } catch (e) {
      /* backend down: the home view stays as it is */
    }
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', load);
  else load();
  window.TodayBriefs = { reload: load };
})();
