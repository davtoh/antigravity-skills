/* Node VM driver for OBS-010 / OBS-011: the unsaved card is parked on Open and restored after Save, Cancel or a reload. */
const vm = require('vm'), fs = require('fs');
const bundle = fs.readFileSync(process.argv[2], 'utf8');
const DRIVEN = ['card', 'kind', 'msg', 'status', 'chips', 'title', 'log', 'cancel-edit', 'pending-shots', 'saved-shots'];
const PARK_KEY = 'frontier_hud_parked_cards_v1:http://x.test';
const SHOT = { png: 'data:image/png;base64,SHOT', tier: 1, size: { w: 1, h: 1 }, dpr: 1, failures: [], tag: 'html', rect: { x: 0, y: 0, w: 1, h: 1 } };
const count = (h, s) => h.split(s).length - 1;
const flush = async () => { for (let i = 0; i < 12; i++) await new Promise(r => setImmediate(r)); };

function makeStorage() {
  const map = new Map();
  return { getItem: k => (map.has(k) ? map.get(k) : null), setItem(k, v) { map.set(k, String(v)); }, removeItem(k) { map.delete(k); } };
}
function makeEl(tag, doc) {
  return { tagName: tag.toUpperCase(), attrs: {}, style: {}, nodeType: 1, value: '', parentNode: null, hidden: false, textContent: '', innerHTML: '',
    className: '', listeners: {}, getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }, setAttribute(k, v) { this.attrs[k] = String(v); },
    addEventListener(t, fn) { (this.listeners[t] = this.listeners[t] || []).push(fn); }, removeEventListener() {}, appendChild(c) { c.parentNode = this; return c; },
    removeChild(c) { return c; }, getRootNode: () => doc, getBoundingClientRect: () => ({ left: 0, top: 0, width: 10, height: 10 }),
    closest() { return null; }, querySelector() { return null; }, querySelectorAll: () => [] };
}
function boot(storage, server) {
  const doc = { defaultView: null, querySelector: () => null, querySelectorAll: () => [], addEventListener() {}, removeEventListener() {} };
  doc.createElement = t => makeEl(t, doc); doc.documentElement = makeEl('html', doc); doc.body = makeEl('body', doc);
  const nodes = {}; DRIVEN.forEach(k => { nodes[k] = makeEl('div', doc); }); nodes.kind.value = 'note'; nodes.card.hidden = true;
  const create = doc.createElement;
  doc.createElement = t => { const el = create(t); el.querySelector = sel => nodes[(sel.match(/^\[data-a=([a-z-]+)\]$/) || [])[1]] || null; return el; };
  const calls = [];
  const win = { __FRONTIER_DEBUG__: true, document: doc, innerWidth: 1000, innerHeight: 800, URL, localStorage: storage, setTimeout,
    location: { pathname: '/', hash: '', href: 'http://x.test/', origin: 'http://x.test' }, console: { error() {} }, history: { pushState() {}, replaceState() {} },
    crypto: require('crypto').webcrypto, addEventListener() {}, removeEventListener() {}, requestAnimationFrame: () => 1, cancelAnimationFrame() {},
    fetch: (url, opts) => { const method = opts.method || 'GET'; calls.push(method + ' ' + url.replace('/api/diagnostics', '')); return server(method, url, opts.body && JSON.parse(opts.body)); } };
  vm.runInNewContext(bundle, { window: win });
  const H = win.__FRONTIER_HUD__;
  H.capture = () => Promise.resolve(Object.assign({}, SHOT));
  const s = { H, nodes, calls, says: () => nodes.status.textContent };
  s.type = text => { nodes.msg.value = text; H.saveComposerDraft(); };
  s.click = attrs => {
    const btn = { tagName: 'BUTTON', getAttribute: k => (k in attrs ? attrs[k] : null),
      closest: sel => (sel.indexOf('details') >= 0 ? null : sel.indexOf('saved-shots') >= 0 ? (attrs.row === 'saved-shots' ? {} : null) : sel === '[data-a]' && !attrs['data-a'] ? null : btn) };
    H.panelEl.listeners.click.forEach(fn => fn({ target: btn }));
  };
  s.card = () => ({ id: H.editingId, msg: nodes.msg.value, kind: nodes.kind.value, links: H.pendingRelated.slice(), picks: H.picks.map(p => p.selector),
    traces: H.allPendingTraces().map(t => t.id), shots: H.pendingShots.length });
  return s;
}
const reply = (status, body) => Promise.resolve({ status, json: () => Promise.resolve(body) });
let patchStatus = 200, hold = null, stored = [];
function server(method, url, body) {
  if (method === 'PATCH') { const r = () => reply(patchStatus, patchStatus === 200 ? { id: url.split('/').pop() } : { message: 'boom' }); return hold ? new Promise(ok => { hold.release = () => ok(r()); }) : r(); }
  if (method === 'POST' && /\/observation$/.test(url)) return reply(201, { id: 'OBS-009' });
  if (method === 'POST') { stored = stored.concat({ n: stored.length + 1, tier: 1, path: 'p' }); return reply(201, { n: stored.length, tier: 1 }); }
  if (method === 'DELETE') { stored = stored.filter(x => String(x.n) !== url.split('/').pop()); return reply(200, {}); }
  if (/\/observations\/OBS-/.test(url)) return reply(200, { id: url.split('/').pop(), screenshots: stored });
  return reply(200, { observations: [], count: 0 });
}
const A = { id: 'OBS-001', kind: 'error', message: 'first' }, B = { id: 'OBS-002', kind: 'idea', message: 'second' };
async function draftCard(s) {
  s.H.openFollowUp('OBS-007'); s.nodes.kind.value = 'idea';
  s.H.addPick({ selector: '#a' }); s.H.addPick({ selector: '#b' });
  s.H.pendingTraces = [{ id: 'rec-1', window: {}, timeline: [{ t: 1, type: 'click', target: '#a' }] }];
  await s.H.dialogCapture(true);
  s.type('my unsaved card');
}

(async () => {
  const out = {};
  let st = makeStorage(), s = boot(st, server);

  await draftCard(s); out.before = s.card();
  s.H.openInComposer(A); out.opened = { card: s.card(), says: s.says(), chips: count(s.nodes['pending-shots'].innerHTML, 'pending-shot') };
  s.click({ 'data-a': 'log' }); await flush();
  out.afterSave = { card: s.card(), says: s.says(), chips: count(s.nodes['pending-shots'].innerHTML, 'data-a="pending-shot"'), parked: st.getItem(PARK_KEY) };

  s.H.openInComposer(A); s.click({ 'data-a': 'cancel-edit' });
  out.afterCancel = { card: s.card(), says: s.says() };

  s.H.openInComposer(A); patchStatus = 500; s.click({ 'data-a': 'log' }); await flush();
  out.failedSave = { card: s.card(), says: s.says(), stillParked: !!st.getItem(PARK_KEY) };
  patchStatus = 200;

  s.H.openInComposer(B); out.secondOpen = s.card();
  s.H.cancelEdit(); out.secondOpenCancel = s.card();

  s.H.openInComposer(A); s.type('edited first'); s.H.openInComposer(B);
  out.nestedOpen = { msg: s.nodes.msg.value, says: s.says() };
  s.H.cancelEdit(); out.nestedBack = { id: s.H.editingId, msg: s.nodes.msg.value, says: s.says() };
  s.H.openInComposer(A); out.sameOpen = { msg: s.nodes.msg.value, says: s.says() };
  s.H.openInComposer(B); s.H.openInComposer(A); out.reopenParked = { id: s.H.editingId, msg: s.nodes.msg.value };
  s.H.cancelEdit(); out.nestedEnd = s.card();

  s.H.openInComposer(A); hold = {}; s.click({ 'data-a': 'log' }); await flush();
  s.H.openInComposer(B); out.openWhileSaving = { id: s.H.editingId, says: s.says() };
  s.H.cancelEdit(); out.cancelWhileSaving = s.H.editingId;
  hold.release(); hold = null; await flush(); out.afterHeldSave = s.card();

  s.H.openInComposer(A);
  s = boot(st, server); await flush();
  out.reloaded = { id: s.H.editingId, says: s.says(), hasPng: (st.getItem(PARK_KEY) || '').includes('SHOT') };
  s.H.cancelEdit(); out.reloadCancel = { card: s.card(), says: s.says() };

  // A clean dialog parks nothing.
  s = boot(makeStorage(), server); s.H.openInComposer(A); out.cleanOpen = s.says(); s.H.openInComposer(B); out.cleanSecond = s.says();
  s.H.cancelEdit(); out.cleanCancel = { card: s.card(), says: s.says() };

  // OBS-010: 2 elements and 5 stored shots.
  stored = [1, 2, 3, 4, 5].map(n => ({ n, tier: n === 5 ? 2 : 1, path: 'p' })); st = makeStorage(); s = boot(st, server);
  const saved = () => s.nodes['saved-shots'].innerHTML, shotCount = () => count(saved(), 'data-da="shot-chip"');
  s.H.openInComposer(Object.assign({ elements: [{ selector: '#a' }, { selector: '#b' }], screenshots: stored }, A));
  out.seven = { elements: count(s.nodes.chips.innerHTML, 'Target: '), shots: shotCount(), xs: count(saved(), 'data-da="remove-shot"'), tier2: count(saved(), '>T2<') };
  s.calls.length = 0; s.click({ 'data-da': 'remove-shot', 'data-id': 'OBS-001', 'data-n': '3' }); await flush();
  out.drawerX = { calls: s.calls.slice(), marked: s.H.removedShots('OBS-001') };
  s.click({ 'data-da': 'remove-shot', 'data-id': 'OBS-001', 'data-n': '3', row: 'saved-shots' }); await flush();
  out.removed = { calls: s.calls.slice(), shots: shotCount(), struck: count(saved(), 'data-removed="true"'), says: s.says() };
  s.click({ 'data-da': 'undo-shot', 'data-id': 'OBS-001', 'data-n': '3', row: 'saved-shots' }); await flush(); /* OBS-031: Save deletes, so keep it */
  await s.H.dialogCapture(true); await flush(); out.captured = shotCount();
  s = boot(st, server); await flush(); out.shotsAfterReload = shotCount();
  s.H.cancelEdit(); out.shotsAfterCancel = saved();

  console.log(JSON.stringify(out)); process.exit(0);
})().catch(e => { console.error(e && e.stack || e); process.exit(1); });
