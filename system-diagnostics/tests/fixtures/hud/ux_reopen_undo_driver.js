/* Node VM driver for Milestone 1 HUD reopen/undo lifecycle, CSRF header, and error surfacing. */
const vm = require('vm'), fs = require('fs');
const bundle = fs.readFileSync(process.argv[2], 'utf8');

function makeEl(tag, attrs) {
  return {
    tagName: tag.toUpperCase(), attrs: Object.assign({}, attrs || {}), children: [], style: {},
    nodeType: 1, value: (attrs && attrs.value) || '', parentNode: null, hidden: false,
    textContent: '', innerHTML: '', className: '', listeners: {},
    getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; },
    setAttribute(k, v) { this.attrs[k] = String(v); },
    addEventListener(n, f) { (this.listeners[n] = this.listeners[n] || []).push(f); },
    removeEventListener() {},
    appendChild(c) { this.children.push(c); c.parentNode = this; return c; },
    getRootNode() { return fakeDoc; },
    getBoundingClientRect: () => ({ x: 1, y: 2, width: 3, height: 4 }),
    closest(sel) {
      let cur = this;
      const m = sel.match(/^\[([a-z-]+)(?:="([^"]*)")?\]$/);
      while (cur && m) {
        if (cur.getAttribute && (m[2] !== undefined ? cur.getAttribute(m[1]) === m[2] : cur.getAttribute(m[1]) !== null)) return cur;
        cur = cur.parentNode;
      }
      return null;
    },
    querySelector(sel) { return this._q ? this._q(sel) : null; },
    querySelectorAll() { return []; },
  };
}

const dstatus = makeEl('div', { 'data-a': 'dstatus' });
const listEl = makeEl('div', { 'data-a': 'list' });
const followupInput = makeEl('textarea', { 'data-da': 'followup-note', value: '' });
const card1 = makeEl('div', { 'data-obs-id': 'OBS-001' });
card1._q = sel => sel === '[data-da=followup-note]' ? followupInput : null;

const fakeDoc = {
  documentElement: makeEl('html'), body: makeEl('body'),
  createElement(tag) {
    const el = makeEl(tag);
    el._q = sel => {
      if (sel === '[data-a=dstatus]') return dstatus;
      if (sel === '[data-a=list]') return listEl;
      if (sel === '[data-obs-id="OBS-001"]') return card1;
      return null;
    };
    return el;
  },
  addEventListener() {}, removeEventListener() {}, querySelectorAll() { return []; },
};

const calls = [];
let nextResponse = { status: 200, json: { observations: [] } };
let rejectNext = false;

function fakeFetch(url, opts) {
  calls.push({ url, method: (opts && opts.method) || 'GET', headers: (opts && opts.headers) || {}, body: opts && opts.body ? JSON.parse(opts.body) : undefined });
  if (rejectNext) { rejectNext = false; return Promise.reject(new Error('offline')); }
  const snap = nextResponse;
  return Promise.resolve({ status: snap.status, json: () => Promise.resolve(snap.json) });
}

const win = {
  __FRONTIER_DEBUG__: true, document: fakeDoc, fetch: fakeFetch,
  location: { href: 'http://127.0.0.1:8000/#live', pathname: '/', hash: '#live', origin: 'http://127.0.0.1:8000' },
  URL: function (u, b) { return new URL(u, b); }, CSS: { escape: s => s },
  history: { pushState() {}, replaceState() {} }, crypto: require('crypto').webcrypto,
  requestAnimationFrame: () => 1, cancelAnimationFrame() {},
  addEventListener() {}, removeEventListener() {},
  Promise, Date, Math, Array, Object, String, RegExp, JSON, console: { error() {}, log() {} },
  encodeURIComponent, parseInt, isNaN,
};
win.window = win;
vm.runInNewContext(bundle, { window: win });

const H = win.__FRONTIER_HUD__;
const flush = () => new Promise(r => setTimeout(r, 0)).then(() => new Promise(r => setTimeout(r, 0)));
function click(da, id) {
  const btn = makeEl('button', Object.assign({ 'data-da': da }, id ? { 'data-id': id } : {}));
  (H.drawerEl.listeners.click || []).forEach(fn => fn({ target: btn }));
}

(async () => {
  await flush();
  const initHeaders = calls.map(c => c.headers['X-Diagnostics-Client']);
  calls.length = 0;

  await H.post({ kind: 'note', message: 'a' });
  await H.getObservation('OBS-001');
  await H.patchObservation('OBS-001', { status: 'open' });
  await H.deleteObservation('OBS-001');
  const methodHeaders = calls.map(c => [c.method, c.headers['X-Diagnostics-Client']]);

  const item = {
    id: 'OBS-001', kind: 'error', status: 'resolved', message: 'orig bug',
    resolution: 'fixed in patch', linked_commit: 'abc1234', resolved_plan: 'my_plan', resolved_milestone: 'M1',
    original_message: 'orig bug', followups: [{ ts: '2026-12-01T00:00:00Z', author: 'qa', note: 'first check' }],
  };
  H.drawerState.items = [item];

  calls.length = 0;
  nextResponse = { status: 500, json: { error: 'boom', message: 'db down' } };
  click('confirm', 'OBS-001');
  await flush();
  const confirmFail = { text: dstatus.textContent, html: dstatus.innerHTML, undo: H.drawerState.lastUndo };

  nextResponse = { status: 403, json: { error: 'forbidden', message: 'denied' } };
  click('reopen', 'OBS-001');
  await flush();
  const reopenFail = { text: dstatus.textContent, undo: H.drawerState.lastUndo };

  nextResponse = { status: 500, json: { error: 'boom', message: 'err' } };
  click('dismiss', 'OBS-001');
  await flush();
  const dismissFail = { text: dstatus.textContent, undo: H.drawerState.lastUndo };

  calls.length = 0;
  nextResponse = { status: 200, json: { id: 'OBS-001', status: 'confirmed' } };
  click('confirm', 'OBS-001');
  await flush();
  const confirmOk = { html: dstatus.innerHTML, undo: H.drawerState.lastUndo };
  calls.length = 0;
  nextResponse = { status: 200, json: { id: 'OBS-001', status: 'resolved' } };
  click('undo');
  await flush();
  const undoConfirm = { body: calls[0].body, text: dstatus.textContent };

  nextResponse = { status: 200, json: { id: 'OBS-001', status: 'open' } };
  click('reopen', 'OBS-001');
  await flush();
  const reopenOk = { html: dstatus.innerHTML, undo: H.drawerState.lastUndo };
  calls.length = 0;
  nextResponse = { status: 400, json: { error: 'invalid_record', message: 'cannot undo' } };
  click('undo');
  await flush();
  const undoFail = { text: dstatus.textContent, undoKept: H.drawerState.lastUndo };
  calls.length = 0;
  nextResponse = { status: 200, json: { id: 'OBS-001', status: 'resolved' } };
  click('undo');
  await flush();
  const undoReopenOk = { body: calls[0].body, text: dstatus.textContent };

  calls.length = 0;
  followupInput.value = '   ';
  click('reopen-followup', 'OBS-001');
  await flush();
  const emptyFollowup = { text: dstatus.textContent, reqs: calls.length };
  followupInput.value = 'still flickers';
  nextResponse = { status: 200, json: { id: 'OBS-001', status: 'open' } };
  click('reopen-followup', 'OBS-001');
  await flush();
  const reopenFollowupOk = { body: calls[0].body, html: dstatus.innerHTML };

  const resolvedHtml = H.drawerUi.renderCard(item, { selectedId: 'OBS-001', drafts: {}, items: [item] });
  const reopenedItem = Object.assign({}, item, { status: 'open', message: 'edited summary' });
  const reopenedHtml = H.drawerUi.renderCard(reopenedItem, { selectedId: 'OBS-001', drafts: {}, items: [reopenedItem] });

  rejectNext = true;
  click('confirm', 'OBS-001');
  await flush();
  const confirmReject = dstatus.textContent;

  console.log(JSON.stringify({
    initHeaders, methodHeaders, confirmFail, reopenFail, dismissFail,
    confirmOk, undoConfirm, reopenOk, undoFail, undoReopenOk,
    emptyFollowup, reopenFollowupOk, resolvedHtml, reopenedHtml, confirmReject,
  }));
})().catch(e => { console.error(e); process.exit(1); });
