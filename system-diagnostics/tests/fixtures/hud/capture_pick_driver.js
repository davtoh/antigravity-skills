/* Node VM driver for OBS-032 (D3): Capture picked shoots only picks without a shot, sends the selector, and says what it skipped. */
const vm = require('vm'), fs = require('fs');
const bundle = fs.readFileSync(process.argv[2], 'utf8');
const flush = async () => { for (let i = 0; i < 12; i++) await new Promise(r => setImmediate(r)); };
function makeEl(tag, id) {
  return { tagName: tag.toUpperCase(), id: id || '', attrs: {}, children: [], style: {}, nodeType: 1, value: '', parentNode: null, hidden: false,
    textContent: '', innerHTML: '', className: '', listeners: {}, getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; },
    setAttribute(k, v) { this.attrs[k] = String(v); }, addEventListener(t, fn) { (this.listeners[t] = this.listeners[t] || []).push(fn); },
    removeEventListener() {}, appendChild(c) { this.children.push(c); c.parentNode = this; return c; }, removeChild(c) { return c; },
    getRootNode() { return fakeDoc; }, getBoundingClientRect: () => ({ left: 0, top: 0, width: 10, height: 10 }), closest() { return null; },
    querySelector() { return null; }, querySelectorAll() { return []; } };
}
const page = { '#a': makeEl('div', 'a'), '#b': makeEl('div', 'b'), '#c': makeEl('div', 'c') };
const fakeDoc = { documentElement: makeEl('html'), body: makeEl('body'), defaultView: null, createElement: t => makeEl(t),
  querySelector: sel => page[sel] || null, querySelectorAll() { return []; }, addEventListener() {}, removeEventListener() {} };
const posts = [];
let nextN = 1;
const reply = (status, body) => Promise.resolve({ status, json: () => Promise.resolve(body) });
const win = { __FRONTIER_DEBUG__: true, document: fakeDoc, innerWidth: 1000, innerHeight: 800,
  location: { pathname: '/', href: 'http://x.test/', origin: 'http://x.test' }, console: { error() {} },
  history: { pushState() {}, replaceState() {} }, CSS: { escape: s => s }, addEventListener() {}, removeEventListener() {},
  crypto: require('crypto').webcrypto, requestAnimationFrame: () => 1, cancelAnimationFrame() {}, setTimeout,
  localStorage: { getItem() { return null; }, setItem() {}, removeItem() {} },
  fetch: (url, opts) => {
    const method = (opts && opts.method) || 'GET';
    if (method === 'POST' && /\/screenshot$/.test(url)) { posts.push(JSON.parse(opts.body).selector || null); return reply(201, { n: nextN++, tier: 1 }); }
    return reply(200, { observations: [], count: 0 });
  } };
vm.runInNewContext(bundle, { window: win });
const H = win.__FRONTIER_HUD__, out = {};
const shot = { png: 'data:image/png;base64,SHOT', tier: 1, size: { w: 1, h: 1 }, dpr: 1, failures: [], tag: 'div', rect: { x: 0, y: 0, w: 1, h: 1 } };
const shotOf = [];
H.capture = el => { shotOf.push(el ? el.id : 'page'); return Promise.resolve(Object.assign({}, shot)); };
const status = makeEl('span');
H.panelEl.querySelector = sel => (sel.indexOf('status') >= 0 ? status : null);
const els = ids => ids.map(s => ({ selector: s }));
const stored = sels => sels.map((s, i) => (s ? { n: i + 1, tier: 1, selector: s } : { n: i + 1, tier: 1 }));

async function drawer(elements, screenshots, mark) {
  const said = [];
  posts.length = 0; shotOf.length = 0;
  if (mark) H.markShot('OBS-001', mark);
  H.captureAction({ id: 'OBS-001', page_path: '/', elements: els(elements), screenshots: stored(screenshots) }, false, t => said.push(t));
  await flush();
  H.clearRemovals('OBS-001');
  return { said, shot: shotOf.slice(), posts: posts.slice() };
}

(async () => {
  out.first = await drawer(['#a', '#b'], []);
  out.again = await drawer(['#a', '#b'], ['#a', '#b']);
  out.third = await drawer(['#a', '#b', '#c'], ['#a', '#b']);
  out.oldShot = await drawer(['#a'], [null]);
  out.marked = await drawer(['#a'], ['#a'], 1);
  // The store keeps a selector cut at 500 chars: a longer pick still matches its stored shot.
  const LONG = '#a' + ' > div'.repeat(100);
  page[LONG] = page['#a'];
  out.longSel = await drawer([LONG], [LONG.slice(0, 500)]);
  // Full page is unchanged: it never skips and sends no selector.
  posts.length = 0; shotOf.length = 0;
  H.captureAction({ id: 'OBS-001', elements: els(['#a']), screenshots: stored(['#a']) }, true, () => {}); await flush();
  out.full = { shot: shotOf.slice(), posts: posts.slice() };
  // Agent requests pass no shot_selectors: they shoot what they asked for.
  shotOf.length = 0;
  const req = await H.captureShots({ id: 'OBS-001', elements: els(['#a']) }, false);
  out.request = { shot: shotOf.slice(), selector: req.results[0].selector };
  // OBS-054: a pick that is not here, on the same path of another site, this site, and an unknown one (through the drawer button).
  out.missing = [];
  for (const site of ['https://a.example.test', 'http://x.test', '']) {
    const said = [];
    H.captureAction({ id: 'OBS-001', page_path: '/', site, elements: els(['#gone']), screenshots: [] }, false, t => said.push(t)); await flush();
    out.missing.push(said[said.length - 1]);
  }
  // Dialog, new observation: the queued shots count, so a second Shot picked shoots nothing.
  H.activePicks = () => els(['#a', '#b']);
  shotOf.length = 0;
  const d1 = await H.dialogCapture(false), d2 = await H.dialogCapture(false);
  out.dialogNew = { first: d1, again: d2, shot: shotOf.slice(), queued: H.pendingShots.map(s => s.selector) };
  // Dialog, editing: stored shots on the observation being edited count.
  H.pendingShots = []; H.editingId = 'OBS-001'; H.savedShots = { id: 'OBS-001', screenshots: stored(['#a']) };
  shotOf.length = 0; posts.length = 0;
  const d3 = await H.dialogCapture(false);
  out.dialogEdit = { says: d3, shot: shotOf.slice(), posts: posts.slice() };
  console.log(JSON.stringify(out));
  process.exit(0);
})();
