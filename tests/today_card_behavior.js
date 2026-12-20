// Behaviour of the Today card against the real static/briefs.js.
// Run by tests/test_today_card.py with node. Prints OK on success.
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const code = fs.readFileSync(path.join(__dirname, '..', 'static', 'briefs.js'), 'utf8');
function assert(ok, msg) { if (!ok) throw new Error(msg); }

function element(tag, cls, text) {
  return {
    tagName: tag,
    className: cls || '',
    textContent: text || '',
    children: [],
    style: {},
    dataset: {},
    id: '',
    href: '',
    target: '',
    rel: '',
    hidden: false,
    appendChild(c) { this.children.push(c); return c; },
    insertBefore(c) { this.children.push(c); return c; },
    remove() {},
    querySelector() { return null; },
    addEventListener(type, fn) { this._onclick = fn; },
    click() { if (this._onclick) this._onclick(); },
  };
}

function boot(data, opts) {
  opts = opts || {};
  const host = element('div');
  host.id = 'emptyState';
  const ctx = {
    console,
    document: {
      createElement: (t) => element(t),
      getElementById: (id) => (id === 'emptyState' ? host : null),
      readyState: 'loading',
      addEventListener() {},
    },
    fetch: function (url) {
      if (opts.fetchThrows) throw new Error('backend down');
      return {
        then(f1) {
          return {
            then(f2) {
              return {
                catch(c) {
                  try { f2(f1({ json: () => data })); } catch (e) { c(e); }
                },
              };
            },
          };
        },
      };
    },
  };
  ctx.window = ctx;
  vm.createContext(ctx);
  vm.runInContext(code, ctx);
  return { host, ctx };
}

function find(root, cls) {
  if (root.className === cls || root.className.split(' ').indexOf(cls) >= 0) return root;
  for (const c of root.children) {
    const hit = find(c, cls);
    if (hit) return hit;
  }
  return null;
}

function findAll(root, cls, out) {
  out = out || [];
  if (root.className.split(' ').indexOf(cls) >= 0) out.push(root);
  for (const c of root.children) findAll(c, cls, out);
  return out;
}

const fiveItems = {
  date: '2026-12-18',
  briefs: [{
    kind: 'morning',
    headline: '3 open items in the project right now.',
    items: [
      { text: 'item one', link: 'file:///home/u/MD/PROGRESS.md#L61', source: 'PROGRESS.md #L61' },
      { text: 'item two', link: '', source: '' },
      { text: 'item three', link: 'file:///home/u/MD/HANDOFF.md#L99', source: 'HANDOFF.md #L99' },
      { text: 'item four', link: '', source: '' },
      { text: 'item five', link: '', source: '' },
    ],
  }],
};

// 1. Full card renders collapsed: headline + first 3 items + a Show full brief button.
let c = boot(fiveItems);
c.ctx.document.readyState = 'complete';
c.ctx.window.TodayBriefs.reload();
const wrap = find(c.host, 'today-briefs');
assert(wrap, 'Today block renders');
assert(find(wrap, 'today-title').textContent === 'Today', 'block titled Today');
assert(find(wrap, 'today-kind').textContent === 'Morning', 'kind label');
assert(find(wrap, 'today-headline').textContent === '3 open items in the project right now.', 'headline');
const items = findAll(wrap, 'today-item');
assert(items.length === 5, 'all items rendered into the DOM');
const visible = () => items.filter((i) => i.style.display !== 'none');
assert(visible().length === 3, 'collapsed to 3 visible items');
const btn = find(wrap, 'today-more');
assert(btn && btn.textContent === 'Show full brief', 'Show full brief button');
assert(!find(wrap, 'today-link'), 'file:// source links never become anchors');

// 2. Expanding shows the rest, source stays text, and it collapses back.
btn.click();
assert(visible().length === 5, 'Show full brief reveals the rest');
assert(find(wrap, 'today-source').textContent === 'PROGRESS.md #L61', 'source shown as text');
btn.click();
assert(visible().length === 3, 'Show less collapses again');

// 3. http(s) links stay clickable with rel noopener.
const httpData = {
  date: '2026-12-18',
  briefs: [{ kind: 'midday', headline: 'h', items: [{ text: 'Call Dana', link: 'https://example.com/x', source: '' }] }],
};
c = boot(httpData);
c.ctx.document.readyState = 'complete';
c.ctx.window.TodayBriefs.reload();
const anchor = find(c.host, 'today-link');
assert(anchor && anchor.href === 'https://example.com/x', 'http link is a real anchor');
assert(anchor.rel === 'noopener noreferrer', 'noopener pinned');

// 4. No briefs: one calm empty line, no fake content.
c = boot({ date: '2026-12-18', briefs: [] });
c.ctx.document.readyState = 'complete';
c.ctx.window.TodayBriefs.reload();
const empty = find(c.host, 'today-empty');
assert(empty, 'calm empty state renders');
assert(empty.textContent === 'No brief yet today.', 'empty state words');
assert(!find(c.host, 'today-card'), 'no cards in the empty state');

// 5. Backend down: nothing renders, nothing throws.
c = boot(null, { fetchThrows: true });
c.ctx.document.readyState = 'complete';
let threw = false;
try { c.ctx.window.TodayBriefs.reload(); } catch (e) { threw = true; }
assert(!threw, 'a failed fetch never throws into the page');
assert(!find(c.host, 'today-briefs'), 'no Today block when the backend is down');

console.log('OK');
