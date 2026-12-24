/* Node VM test driver for Session 6 Milestone 2 (OBS-160): localStorage draft persistence across reloads. */
const vm = require('vm'), fs = require('fs');
const bundle = fs.readFileSync(process.argv[2], 'utf8');

function makeStorage() {
  const map = new Map();
  return {
    _map: map,
    getItem(k) { return map.has(k) ? map.get(k) : null; },
    setItem(k, v) { map.set(String(k), String(v)); },
    removeItem(k) { map.delete(String(k)); },
  };
}

function makeEl(tag, attrs, fakeDoc) {
  return {
    tagName: tag.toUpperCase(), attrs: Object.assign({}, attrs || {}), children: [], style: {},
    nodeType: 1, value: (attrs && attrs.value) || '', parentNode: null, hidden: false,
    textContent: '', innerHTML: '', className: '', title: '', listeners: {},
    getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; },
    setAttribute(k, v) { this.attrs[k] = String(v); },
    addEventListener(n, f) { (this.listeners[n] = this.listeners[n] || []).push(f); },
    removeEventListener(n, f) { this.listeners[n] = (this.listeners[n] || []).filter(x => x !== f); },
    appendChild(c) { this.children.push(c); c.parentNode = this; return c; },
    removeChild(c) { this.children = this.children.filter(x => x !== c); c.parentNode = null; return c; },
    getRootNode() { return fakeDoc; },
    getBoundingClientRect: () => ({ x: 1, y: 2, width: 320, height: 180 }),
    closest(sel) {
      let cur = this;
      while (cur) {
        const m = sel.match(/^\[([a-z-]+)(?:="([^"]*)")?\]$/);
        if (m && cur.getAttribute && (m[2] !== undefined ? cur.getAttribute(m[1]) === m[2] : cur.getAttribute(m[1]) !== null)) return cur;
        cur = cur.parentNode;
      }
      return null;
    },
    querySelector(sel) { return this._q ? this._q(sel) : null; },
    querySelectorAll() { return []; },
  };
}

function bootHud(storage, store, origin) {
  const calls = [];
  const fakeDoc = {
    documentElement: null, body: null, querySelector() { return null; }, querySelectorAll() { return []; },
    addEventListener() {}, removeEventListener() {}, defaultView: null,
  };
  fakeDoc.documentElement = makeEl('html', {}, fakeDoc);
  fakeDoc.body = makeEl('body', {}, fakeDoc);
  const panelNodes = {
    card: makeEl('div', { 'data-a': 'card' }, fakeDoc), title: makeEl('strong', { 'data-a': 'title' }, fakeDoc),
    kind: makeEl('select', { 'data-a': 'kind', value: 'note' }, fakeDoc), msg: makeEl('textarea', { 'data-a': 'msg', value: '' }, fakeDoc),
    status: makeEl('span', { 'data-a': 'status' }, fakeDoc), chips: makeEl('div', { 'data-a': 'chips' }, fakeDoc),
    rec: makeEl('button', { 'data-a': 'rec' }, fakeDoc), pick: makeEl('button', { 'data-a': 'pick' }, fakeDoc),
    log: makeEl('button', { 'data-a': 'log' }, fakeDoc), 'cancel-edit': makeEl('button', { 'data-a': 'cancel-edit' }, fakeDoc),
    count: makeEl('span', { 'data-a': 'count' }, fakeDoc), qcount: makeEl('span', { 'data-a': 'qcount' }, fakeDoc),
    'msg-count': makeEl('div', { 'data-a': 'msg-count' }, fakeDoc),
  };
  panelNodes.card.hidden = true;
  const drawerNodes = {
    dstatus: makeEl('div', { 'data-a': 'dstatus', 'data-da': 'dstatus' }, fakeDoc),
    list: makeEl('div', { 'data-a': 'list' }, fakeDoc),
    filter: makeEl('select', { 'data-da': 'filter', value: 'active' }, fakeDoc),
    page: makeEl('select', { 'data-da': 'page', value: 'all' }, fakeDoc),
    sort: makeEl('button', { 'data-da': 'sort' }, fakeDoc),
    search: makeEl('input', { 'data-da': 'search', value: '' }, fakeDoc),
  };
  const cardRegistry = {};
  fakeDoc.createElement = function (tag) {
    const el = makeEl(tag, {}, fakeDoc);
    el._q = sel => {
      const mObs = sel.match(/^\[data-obs-id="([^"]+)"\]$/);
      if (mObs) return cardRegistry[mObs[1]] || null;
      const mA = sel.match(/^\[data-a=([a-z-]+)\]$/);
      if (mA) return (el.className === 'fh-drawer' ? drawerNodes[mA[1]] : panelNodes[mA[1]]) || null;
      const mD = sel.match(/^\[data-da=([a-z-]+)\]$/);
      if (mD) return drawerNodes[mD[1]] || null;
      return null;
    };
    return el;
  };
  class FakeHeaders { constructor(i) { this.m = Object.assign({}, i || {}); } set(k, v) { this.m[k] = v; } }
  function fakeFetch(url, opts) {
    const method = (opts && opts.method) || 'GET';
    const body = opts && opts.body ? JSON.parse(opts.body) : null;
    calls.push({ url: String(url), method, body });
    if (method === 'GET' && url.includes('/observations?')) {
      return Promise.resolve({ status: 200, json: () => Promise.resolve({ count: store.length, observations: store.slice() }) });
    }
    if (method === 'POST' && url.endsWith('/observation')) {
      return Promise.resolve({ status: 201, json: () => Promise.resolve({ id: 'OBS-009', traces: body.traces || [] }) });
    }
    if (method === 'PATCH' && url.includes('/observations/')) {
      const id = url.split('/').pop();
      const item = store.find(x => x.id === id);
      if (item && body) {
        if (body.kind) item.kind = body.kind;
        if (body.message !== undefined) item.message = body.message;
      }
      return Promise.resolve({ status: 200, json: () => Promise.resolve({ id, kind: item && item.kind, message: item && item.message, traces: body && body.add_trace ? [body.add_trace] : [] }) });
    }
    if (method === 'DELETE' && url.includes('/observations/')) {
      const id = url.split('/').pop();
      const idx = store.findIndex(x => x.id === id);
      if (idx >= 0) store.splice(idx, 1);
      return Promise.resolve({ status: 200, json: () => Promise.resolve({ deleted: id }) });
    }
    return Promise.resolve({ status: 200, json: () => Promise.resolve({}) });
  }
  const orig = origin || 'http://127.0.0.1:8000';
  const win = {
    __FRONTIER_DEBUG__: true, document: fakeDoc, fetch: fakeFetch, Headers: FakeHeaders, URL,
    localStorage: storage,
    location: { href: orig + '/#live', origin: orig, pathname: '/', hash: '#live' },
    console: { error() {} }, history: { pushState() {}, replaceState() {} },
    addEventListener() {}, removeEventListener() {}, innerWidth: 1280, innerHeight: 720,
  };
  fakeDoc.defaultView = win;
  vm.runInNewContext(bundle, { window: win, document: fakeDoc, Date, Math, Array, Object, String, Number, RegExp, Promise, JSON, URL, Uint8Array, encodeURIComponent, parseInt });
  return { H: win.__FRONTIER_HUD__, panelNodes, drawerNodes, cardRegistry, fakeDoc, calls };
}

function makeCard(id, kindVal, msgVal, fakeDoc) {
  const card = makeEl('div', { 'data-obs-id': id }, fakeDoc);
  const kEl = makeEl('select', { 'data-da': 'kind', value: kindVal }, fakeDoc);
  const mEl = makeEl('textarea', { 'data-da': 'msg', value: msgVal }, fakeDoc);
  const sBtn = makeEl('button', { 'data-da': 'save', 'data-id': id }, fakeDoc);
  card.appendChild(kEl); card.appendChild(mEl); card.appendChild(sBtn);
  card._q = sel => (sel === '[data-da=kind]' ? kEl : sel === '[data-da=msg]' ? mEl : sel === '[data-da=save]' ? sBtn : null);
  return { card, kEl, mEl, sBtn };
}

const flush = () => new Promise(r => setImmediate(r));

(async () => {
  const out = {};
  const storage = makeStorage();
  const store = [
    { id: 'OBS-001', kind: 'note', status: 'open', page_path: '/#live', message: 'initial one', elements: [], related_ids: [], traces: [] },
    { id: 'OBS-002', kind: 'idea', status: 'open', page_path: '/#live', message: 'initial two', elements: [], related_ids: [], traces: [] },
  ];
  const dKey = 'frontier_hud_drawer_drafts_v1:http://127.0.0.1:8000';
  const cKey = 'frontier_hud_composer_draft_v1:http://127.0.0.1:8000';

  // 1. Drawer draft edit -> persisted in localStorage -> survives reload -> cleared on save
  const s1 = bootHud(storage, store);
  s1.H.toggleDrawer(true);
  await flush();
  const c1 = makeCard('OBS-001', 'error', 'unsaved drawer edit', s1.fakeDoc);
  s1.cardRegistry['OBS-001'] = c1.card;
  s1.H.drawerEl.listeners.input[0]({ target: c1.mEl });
  s1.H.drawerEl.listeners.change[0]({ target: c1.kEl });
  out.drawerDraftStored = JSON.parse(storage.getItem(dKey) || 'null');

  // Simulate page reload into s2
  const s2 = bootHud(storage, store);
  out.drawerDraftRehydrated = s2.H.drawerState.drafts['OBS-001'] || null;
  s2.H.drawerState.selectedId = 'OBS-001';
  s2.H.toggleDrawer(true);
  await flush();
  const listHtml = s2.drawerNodes.list.innerHTML;
  out.reloadedCardHasDirtyBadge = listHtml.includes('data-dirty="true"') && listHtml.includes('data-da="dirty-badge"');
  out.reloadedCardHasDraftMsg = listHtml.includes('unsaved drawer edit') && listHtml.includes('Save *');

  // Save OBS-001 in drawer -> clears draft from memory and localStorage
  const c2 = makeCard('OBS-001', 'error', 'unsaved drawer edit', s2.fakeDoc);
  s2.cardRegistry['OBS-001'] = c2.card;
  s2.H.drawerEl.listeners.click[0]({ target: c2.sBtn });
  await flush(); await flush();
  out.drawerDraftClearedOnSave = storage.getItem(dKey) === null && !('OBS-001' in s2.H.drawerState.drafts);

  // Edit OBS-002 then delete -> clears draft from localStorage
  const cDel = makeCard('OBS-002', 'idea', 'dirty before delete', s2.fakeDoc);
  s2.cardRegistry['OBS-002'] = cDel.card;
  s2.H.drawerEl.listeners.input[0]({ target: cDel.mEl });
  const delConfirm = makeEl('button', { 'data-da': 'delete-confirm', 'data-id': 'OBS-002' }, s2.fakeDoc);
  s2.H.drawerEl.listeners.click[0]({ target: delConfirm });
  await flush(); await flush();
  out.drawerDraftClearedOnDelete = storage.getItem(dKey) === null && !('OBS-002' in s2.H.drawerState.drafts);

  // 2. Composer dirty state -> persisted (scrubbed) -> survives reload -> cleared on save
  s2.H.openFollowUp('OBS-001');
  s2.panelNodes.kind.value = 'idea';
  s2.H.panelEl.listeners.change[0]({ target: s2.panelNodes.kind });
  s2.panelNodes.msg.value = 'persisted composer note';
  s2.H.panelEl.listeners.input[0]({ target: s2.panelNodes.msg });
  s2.H.addPick({ selector: '#save-btn', rect: { x: 1, y: 2, width: 10, height: 10 }, attrs: { tag: 'button', value: 'TOP_SECRET' } });
  const r1 = s2.H.record(); s2.H.log('click', '#btn-1'); s2.H.stop();
  const r2 = s2.H.record(); s2.H.log('click', '#btn-2'); s2.H.stop();
  const rawComposer = storage.getItem(cKey) || '';
  out.composerDraftScrubbed = !rawComposer.includes('TOP_SECRET');

  // Simulate reload into s3
  const s3 = bootHud(storage, store);
  out.restoredComposer = {
    panelOpen: s3.H.panelOpen,
    cardHidden: s3.panelNodes.card.hidden,
    kind: s3.panelNodes.kind.value,
    msg: s3.panelNodes.msg.value,
    pendingRelated: s3.H.pendingRelated.slice(),
    pickSel: s3.H.picks[0] ? s3.H.picks[0].selector : null,
    pendingTraceIds: s3.H.pendingTraces.map(t => t.id),
    status: s3.panelNodes.status.textContent,
  };
  out.expectedTraceIds = [r1, r2];

  // Save composer observation -> clears localStorage key
  await s3.H.logObservation(s3.panelNodes.kind.value, s3.panelNodes.msg.value);
  out.composerClearedOnSave = storage.getItem(cKey) === null && s3.panelNodes.msg.value === '' && s3.H.pendingTraces.length === 0;

  // 3. Edit-mode composer draft survives reload and clears on cancelEdit
  s3.H.openInComposer(store[0]);
  s3.panelNodes.msg.value = 'editing draft in composer';
  s3.H.panelEl.listeners.input[0]({ target: s3.panelNodes.msg });
  const s4 = bootHud(storage, store);
  out.restoredEditId = s4.H.editingId;
  out.restoredEditStatus = s4.panelNodes.status.textContent;
  s4.H.cancelEdit();
  out.composerClearedOnCancel = storage.getItem(cKey) === null;

  // 4. Origin isolation + corrupt JSON resilience
  s4.panelNodes.msg.value = 'origin-8000-only';
  s4.H.panelEl.listeners.input[0]({ target: s4.panelNodes.msg });
  const sOtherOrigin = bootHud(storage, store, 'http://127.0.0.1:9999');
  out.otherOriginIsolated = sOtherOrigin.panelNodes.msg.value === '' && sOtherOrigin.H.panelOpen === false;

  const badStorage = makeStorage();
  badStorage.setItem(dKey, '{corrupt json');
  badStorage.setItem(cKey, 'not-json');
  const sBad = bootHud(badStorage, store);
  out.corruptStorageSafe = Object.keys(sBad.H.drawerState.drafts).length === 0 && sBad.H.panelOpen === false;

  process.stdout.write(JSON.stringify(out));
})().catch(err => { process.stderr.write(String(err.stack || err)); process.exit(1); });
