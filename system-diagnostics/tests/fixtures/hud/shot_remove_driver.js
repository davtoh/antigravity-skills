/* Node VM driver for OBS-031 (Delete on Save): the x on a stored shot marks it, Save deletes, Cancel or closing the card keeps it. */
const vm = require('vm'), fs = require('fs');
const bundle = fs.readFileSync(process.argv[2], 'utf8');
const DRIVEN = ['card', 'kind', 'msg', 'status', 'chips', 'title', 'log', 'cancel-edit', 'pending-shots', 'saved-shots', 'dstatus', 'list'];
const flush = async () => { for (let i = 0; i < 12; i++) await new Promise(r => setImmediate(r)); };
const count = (h, s) => h.split(s).length - 1;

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
const reply = (status, body) => Promise.resolve({ status, json: () => Promise.resolve(body) });
const SHOTS = [1, 2, 3].map(n => ({ n, tier: 1, path: 'p' + n }));
let failN = [], patchStatus = 200;
function server(method, url) {
  const n = url.split('/').pop();
  if (method === 'DELETE') return failN.indexOf(n) >= 0 ? reply(500, { error: 'io', message: 'disk busy' }) : reply(200, { deleted: true, n: +n });
  if (method === 'PATCH') return patchStatus === 200 ? reply(200, { id: 'OBS-001' }) : reply(patchStatus, { error: 'io', message: 'boom' });
  if (/\/observations\/OBS-/.test(url)) return reply(200, { id: 'OBS-001', screenshots: SHOTS });
  return reply(200, { observations: [], count: 0 });
}
function boot() {
  const doc = { defaultView: null, querySelector: () => null, querySelectorAll: () => [], addEventListener() {}, removeEventListener() {} };
  doc.createElement = t => makeEl(t, doc); doc.documentElement = makeEl('html', doc); doc.body = makeEl('body', doc);
  const nodes = {}; DRIVEN.forEach(k => { nodes[k] = makeEl('div', doc); }); nodes.kind.value = 'note'; nodes.card.hidden = true;
  const create = doc.createElement;
  doc.createElement = t => { const el = create(t); el.querySelector = sel => nodes[(sel.match(/^\[data-a=([a-z-]+)\]$/) || [])[1]] || null; return el; };
  const calls = [];
  const win = { __FRONTIER_DEBUG__: true, document: doc, innerWidth: 1000, innerHeight: 800, URL, localStorage: makeStorage(), setTimeout,
    location: { pathname: '/', hash: '', href: 'http://x.test/', origin: 'http://x.test' }, console: { error() {} }, history: { pushState() {}, replaceState() {} },
    crypto: require('crypto').webcrypto, addEventListener() {}, removeEventListener() {}, requestAnimationFrame: () => 1, cancelAnimationFrame() {},
    fetch: (url, opts) => { const method = opts.method || 'GET'; calls.push(method + ' ' + url.replace('/api/diagnostics', '')); return server(method, url); } };
  vm.runInNewContext(bundle, { window: win });
  const H = win.__FRONTIER_HUD__;
  /* the drawer card the Save action reads its kind and message from */
  const cardKind = makeEl('select', doc), cardMsg = makeEl('textarea', doc), drawerCard = makeEl('div', doc);
  cardKind.value = 'note'; cardMsg.value = 'stored';
  drawerCard.querySelector = sel => (sel === '[data-da=kind]' ? cardKind : sel === '[data-da=msg]' ? cardMsg : null);
  const dq = H.drawerEl.querySelector;
  H.drawerEl.querySelector = sel => (sel.indexOf('data-obs-id') >= 0 ? drawerCard : dq(sel));
  const s = { H, nodes, calls, says: () => nodes.status.textContent, dsays: () => nodes.dstatus.textContent };
  s.dclick = (da, n) => {
    const attrs = { 'data-da': da, 'data-id': 'OBS-001', 'data-n': n === undefined ? null : String(n) };
    const btn = { getAttribute: k => (k in attrs ? attrs[k] : null), closest() { return btn; } };
    H.drawerEl.listeners.click.forEach(fn => fn({ target: btn }));
  };
  s.pclick = (da, n) => {
    const attrs = { 'data-da': da, 'data-id': 'OBS-001', 'data-n': String(n) };
    const btn = { tagName: 'BUTTON', getAttribute: k => (k in attrs ? attrs[k] : null),
      closest: sel => (sel.indexOf('details') >= 0 ? null : sel.indexOf('saved-shots') >= 0 ? {} : btn) };
    H.panelEl.listeners.click.forEach(fn => fn({ target: btn }));
  };
  s.sent = () => calls.filter(c => /^(DELETE|PATCH)/.test(c));
  return s;
}
const ENTRY = { id: 'OBS-001', kind: 'note', message: 'stored', screenshots: SHOTS };

(async () => {
  const out = {}, s = boot(), H = s.H, list = () => s.nodes.list.innerHTML;
  H.drawerState.items = [Object.assign({ status: 'open' }, ENTRY)]; H.drawerState.selectedId = 'OBS-001';
  await flush();

  // Drawer: mark shot 2, then close the card.
  s.calls.length = 0; s.dclick('remove-shot', 2); await flush();
  out.drawerMark = { struck: count(list(), 'data-removed="true"'), undo: count(list(), 'data-da="undo-shot"'), xs: count(list(), 'data-da="remove-shot"'),
    saveStar: list().indexOf('Save *') >= 0, says: s.dsays(), sent: s.sent() };
  s.dclick('select'); await flush();
  out.drawerClose = { removed: H.removedShots('OBS-001'), sent: s.sent() };

  // Drawer: mark 1 and 3, Save.
  s.dclick('select'); s.calls.length = 0; s.dclick('remove-shot', 1); s.dclick('remove-shot', 3); s.dclick('save'); await flush();
  out.drawerSave = { sent: s.sent(), says: s.dsays(), removed: H.removedShots('OBS-001') };

  // Drawer: mark 2, Undo, Save.
  s.calls.length = 0; s.dclick('remove-shot', 2); s.dclick('undo-shot', 2); await flush();
  out.drawerUndoList = { struck: count(list(), 'data-removed="true"'), says: s.dsays() };
  s.dclick('save'); await flush();
  out.drawerUndo = s.sent();

  // Drawer: DELETE fails on Save.
  failN = ['2']; s.calls.length = 0; s.dclick('remove-shot', 1); s.dclick('remove-shot', 2); s.dclick('save'); await flush();
  out.drawerFail = { sent: s.sent(), says: s.dsays(), removed: H.removedShots('OBS-001') };
  failN = [];

  // Dialog: mark shot 1 in the saved-shots row, then Cancel edit.
  H.drawerState.selectedId = null; H.openInComposer(ENTRY); s.calls.length = 0;
  s.pclick('remove-shot', 1); await flush();
  const saved = () => s.nodes['saved-shots'].innerHTML;
  out.dialogMark = { struck: count(saved(), 'data-removed="true"'), undo: count(saved(), 'data-da="undo-shot"'), says: s.says(), sent: s.sent() };
  H.cancelEdit(); await flush();
  out.dialogCancel = { removed: H.removedShots('OBS-001'), sent: s.sent() };

  // Dialog: a refused Save (empty message) deletes nothing and keeps the mark.
  H.openInComposer(ENTRY); s.calls.length = 0; s.pclick('remove-shot', 1);
  await H.logObservation('note', ''); await flush();
  out.dialogRefused = { removed: H.removedShots('OBS-001'), sent: s.sent() };
  H.cancelEdit();

  // Dialog: mark 1, Undo, mark 3, Save.
  H.openInComposer(ENTRY); s.calls.length = 0; s.pclick('remove-shot', 1); s.pclick('undo-shot', 1); s.pclick('remove-shot', 3);
  await H.logObservation('note', 'edited'); await flush();
  out.dialogSave = { sent: s.sent(), says: s.says(), removed: H.removedShots('OBS-001') };

  // Dialog: DELETE fails on Save.
  failN = ['2']; H.openInComposer(ENTRY); s.calls.length = 0; s.pclick('remove-shot', 2);
  await H.logObservation('note', 'edited again'); await flush();
  out.dialogFail = { sent: s.sent(), says: s.says(), err: s.nodes.status.className };

  H.cancelEdit();

  // Save fails (PATCH 500) and the DELETE fails too: both are said, and no chip stays struck without a mark behind it.
  failN = ['1']; patchStatus = 500;
  H.openInComposer(ENTRY); s.calls.length = 0; s.pclick('remove-shot', 1);
  await H.logObservation('note', 'edited'); await flush();
  out.dialogPatchFail = { sent: s.sent(), says: s.says(), struck: count(saved(), 'data-removed="true"'), removed: H.removedShots('OBS-001') };
  H.cancelEdit(); H.drawerState.selectedId = 'OBS-001'; s.calls.length = 0;
  s.dclick('remove-shot', 1); s.dclick('save'); await flush();
  out.drawerPatchFail = { sent: s.sent(), says: s.dsays(), struck: count(list(), 'data-removed="true"'), removed: H.removedShots('OBS-001') };
  failN = []; patchStatus = 200;

  console.log(JSON.stringify(out)); process.exit(0);
})().catch(e => { console.error(e && e.stack || e); process.exit(1); });
