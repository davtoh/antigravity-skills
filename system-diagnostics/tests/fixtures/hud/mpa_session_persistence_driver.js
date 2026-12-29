/* Node VM test driver for OBS-010: HUD MPA sessionStorage persistence across reloads. */
const vm = require('vm');
const fs = require('fs');
const assert = require('assert');

const bundle = fs.readFileSync(process.argv[2], 'utf8');
const tapBundle = fs.readFileSync(process.argv[3], 'utf8');
const bridgeSrc = process.argv[4] ? fs.readFileSync(process.argv[4], 'utf8') : '';
const SESSION_KEY = 'frontier_hud_session_v1:http://app.example.test';

function makeSessionStorage(opts) {
  const map = new Map();
  const mode = (opts && opts.throwMode) || null;
  return {
    _map: map,
    getItem(k) {
      if (mode === 'all' || mode === 'get') throw new Error('SecurityError');
      return map.has(k) ? map.get(k) : null;
    },
    setItem(k, v) {
      if (mode === 'all' || mode === 'set') throw new Error('QuotaExceededError');
      map.set(String(k), String(v));
    },
    removeItem(k) {
      if (mode === 'all' || mode === 'remove') throw new Error('SecurityError');
      map.delete(String(k));
    },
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
    insertAdjacentHTML() {}, getRootNode() { return fakeDoc; },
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

function bootHud(opts) {
  const storage = opts.sessionStorage;
  const path = opts.pathname || '/page1';
  const origin = opts.origin || 'http://app.example.test';
  const winListeners = {};
  const counters = { raf: 0, po: 0, intervals: 0, fetchCalls: 0 };
  let nowVal = opts.initialNow || 100;
  let poCallback = null;
  let rafCb = null;
  const fakeDoc = {
    documentElement: null,
    body: null,
    querySelector() { return null; },
    querySelectorAll() { return []; },
    addEventListener() {},
    removeEventListener() {},
    defaultView: null,
  };
  fakeDoc.documentElement = makeEl('html', {}, fakeDoc);
  fakeDoc.body = makeEl('body', {}, fakeDoc);
  const nodes = {
    card: makeEl('div', { 'data-a': 'card' }, fakeDoc),
    title: makeEl('strong', { 'data-a': 'title' }, fakeDoc),
    kind: makeEl('select', { 'data-a': 'kind', value: 'note' }, fakeDoc),
    msg: makeEl('textarea', { 'data-a': 'msg', value: '' }, fakeDoc),
    status: makeEl('span', { 'data-a': 'status' }, fakeDoc),
    chips: makeEl('div', { 'data-a': 'chips' }, fakeDoc),
    rec: makeEl('button', { 'data-a': 'rec' }, fakeDoc),
    pick: makeEl('button', { 'data-a': 'pick' }, fakeDoc),
    log: makeEl('button', { 'data-a': 'log' }, fakeDoc),
    toggle: makeEl('button', { 'data-a': 'toggle' }, fakeDoc),
    'cancel-edit': makeEl('button', { 'data-a': 'cancel-edit' }, fakeDoc),
    'perf-toggle': makeEl('button', { 'data-a': 'perf-toggle' }, fakeDoc),
    'perf-bar': makeEl('div', { 'data-a': 'perf-bar' }, fakeDoc),
    'perf-readout': makeEl('span', { 'data-a': 'perf-readout' }, fakeDoc),
    'drawer-quick': makeEl('button', { 'data-a': 'drawer-quick' }, fakeDoc),
    'session-cont': makeEl('div', { 'data-a': 'session-cont' }, fakeDoc),
    dstatus: makeEl('div', { 'data-a': 'dstatus' }, fakeDoc),
  };
  nodes.card.hidden = true;
  nodes['perf-bar'].hidden = true;
  nodes['session-cont'].hidden = true;
  fakeDoc.createElement = function (tag) {
    const el = makeEl(tag, {}, fakeDoc);
    el._q = (sel) => {
      const m = sel.match(/^\[data-a=([a-z-]+)\]$/);
      return m ? (nodes[m[1]] || null) : null;
    };
    return el;
  };
  class FakeHeaders {
    constructor(i) { this.m = Object.assign({}, i || {}); }
    set(k, v) { this.m[k] = v; }
  }
  const origFetch = async function (url, fopts) {
    counters.fetchCalls++;
    if (String(url).includes('/api/diagnostics/perf')) {
      return { status: 200, ok: true, json: async () => ({ cpu_pct: 12 }) };
    }
    if (fopts && fopts.method === 'POST' && String(url).endsWith('/observation')) {
      const b = fopts.body ? JSON.parse(fopts.body) : {};
      return { status: 201, ok: true, json: async () => ({ id: 'OBS-101', traces: b.traces || [] }) };
    }
    if (fopts && fopts.method === 'PATCH' && String(url).includes('/observations/')) {
      const b = fopts.body ? JSON.parse(fopts.body) : {};
      return { status: 200, ok: true, json: async () => ({ id: 'OBS-101', traces: b.add_trace ? [b.add_trace] : [] }) };
    }
    return { status: 200, ok: true, json: async () => ({ observations: [], total: 0 }) };
  };
  const origXhrOpen = function (method, url) { this.method = method; this.url = url; this.headers = {}; this.status = 200; this._ls = {}; counters.xhrOpenCalls = (counters.xhrOpenCalls || 0) + 1; };
  const origXhrSend = function () {
    counters.xhrSendCalls = (counters.xhrSendCalls || 0) + 1;
    counters.lastXhrHeaders = Object.assign({}, this.headers || {});
    ((this._ls && this._ls.loadend) || []).slice().forEach(fn => fn());
  };
  function OrigXhr() {}
  OrigXhr.prototype.open = origXhrOpen;
  OrigXhr.prototype.send = origXhrSend;
  OrigXhr.prototype.setRequestHeader = function (k, v) { (this.headers = this.headers || {})[k] = v; };
  OrigXhr.prototype.addEventListener = function (n, f) { ((this._ls = this._ls || {})[n] = this._ls[n] || []).push(f); };
  function OrigWs() { this.addEventListener = function () {}; }
  const win = {
    __FRONTIER_DEBUG__: true,
    document: fakeDoc,
    fetch: origFetch,
    Headers: FakeHeaders,
    XMLHttpRequest: OrigXhr,
    WebSocket: OrigWs,
    URL,
    localStorage: opts.localStorage || makeSessionStorage(),
    location: { href: origin + path, origin, pathname: path, hash: '' },
    console: { error() {}, warn() {}, log() {} },
    history: {
      pushState(_s, _t, u) { if (u) { const p = String(u); win.location.pathname = p; win.location.href = origin + p; } },
      replaceState(_s, _t, u) { if (u) { const p = String(u); win.location.pathname = p; win.location.href = origin + p; } },
    },
    performance: { now: () => nowVal },
    requestAnimationFrame: (cb) => { counters.raf++; rafCb = cb; return counters.raf; },
    cancelAnimationFrame: () => {},
    setInterval: () => { counters.intervals++; return counters.intervals; },
    clearInterval: () => {},
    PerformanceObserver: function (cb) {
      counters.po++;
      poCallback = cb;
      this.observe = () => {};
      this.disconnect = () => {};
      this.takeRecords = () => [];
    },
    addEventListener(n, f) { (winListeners[n] = winListeners[n] || []).push(f); },
    removeEventListener(n, f) { winListeners[n] = (winListeners[n] || []).filter(x => x !== f); },
    innerWidth: 1280,
    innerHeight: 720,
  };
  if (opts.defineThrowingGetter) {
    Object.defineProperty(win, 'sessionStorage', { get() { throw new Error('blocked'); } });
  } else {
    win.sessionStorage = storage;
  }
  fakeDoc.defaultView = win;
  vm.runInNewContext(bundle, {
    window: win, document: fakeDoc, Date, Math, Array, Object, String, Number,
    RegExp, Promise, JSON, URL, Uint8Array, encodeURIComponent, parseInt, isFinite,
  });
  return {
    win, H: win.__FRONTIER_HUD__, nodes, winListeners, counters, origFetch, origXhrOpen, origXhrSend,
    fire(name) { (winListeners[name] || []).slice().forEach(fn => fn({ type: name })); },
    emitLongTask(dur) { if (poCallback) poCallback({ getEntries: () => [{ duration: dur }] }); },
    emitRaf(ts) { if (rafCb) rafCb(ts); },
    advanceNow(ms) { nowVal += ms; },
  };
}

const flush = () => new Promise(r => setImmediate(r));

(async () => {
  // 1. Empty sessionStorage => inert perf & closed panel
  const cleanStore = makeSessionStorage();
  const s0 = bootHud({ sessionStorage: cleanStore });
  assert.strictEqual(s0.H.panelOpen, false);
  assert.strictEqual(s0.H.perfEnabled(), false);
  assert.strictEqual(s0.H.isRecording(), false);
  assert.strictEqual(s0.counters.raf, 0);
  assert.strictEqual(s0.counters.po, 0);
  assert.strictEqual(s0.H.drawerState.open, false);
  assert.strictEqual(s0.H.drawerEl.hidden, true);
  assert.strictEqual(s0.nodes['session-cont'].hidden, true);
  assert.strictEqual(cleanStore.getItem(SESSION_KEY), null);

  // 2. Open dialog, set tab, open drawer, record > 50 events (part rollover), enable perf, collect samples, navigate MPA
  const shared = makeSessionStorage();
  const s1 = bootHud({ sessionStorage: shared, pathname: '/page1', initialNow: 100 });
  s1.H.panelOpen = true;
  s1.nodes.card.hidden = false;
  s1.H.setActiveTab('drawer');
  s1.H.toggleDrawer(true);
  s1.nodes.msg.value = 'Draft note across reload';
  s1.H.updateUi('drafting');
  const recId = s1.H.record();
  for (let i = 0; i < 53; i++) s1.H.log('click', '#btn-' + i);
  assert.strictEqual(s1.H.recParts.length, 1);
  assert.strictEqual(s1.H.timeline.length, 3);
  assert.strictEqual(s1.H.recCount(), 53);
  assert.strictEqual(s1.nodes['session-cont'].hidden, true); // fresh start is not "resumed"

  s1.H.togglePerf(true);
  s1.emitRaf(100);
  s1.emitRaf(120); // 50 fps sample
  s1.emitLongTask(65);
  s1.advanceNow(500);
  await s1.win.fetch('/api/items');
  await s1.H.sampleServerPerf();
  s1.fire('pagehide');

  const rawSaved = JSON.parse(shared.getItem(SESSION_KEY));
  assert.strictEqual(rawSaved.v, 1);
  assert.strictEqual(rawSaved.ui.panelOpen, true);
  assert.strictEqual(rawSaved.ui.drawerOpen, true);
  assert.strictEqual(rawSaved.ui.activeTab, 'drawer');
  assert.strictEqual(rawSaved.draft.hasMessage, true);
  assert.strictEqual(rawSaved.record.active, true);
  assert.strictEqual(rawSaved.record.id, recId);
  assert.strictEqual(rawSaved.record.parts.length, 1);
  assert.strictEqual(rawSaved.record.timeline.length, 4); // 3 clicks + 1 fetch '/api/items'
  assert.strictEqual(rawSaved.perf.on, true);
  assert.strictEqual(rawSaved.perf.longTasks, 1);
  assert.ok(rawSaved.perf.server && rawSaved.perf.server.cpu_pct === 12);

  // Page 2 reload (fresh VM sharing sessionStorage)
  const s2 = bootHud({ sessionStorage: shared, pathname: '/page2', initialNow: 10 });
  assert.strictEqual(s2.H.panelOpen, true);
  assert.strictEqual(s2.nodes.card.hidden, false);
  assert.strictEqual(s2.H.drawerState.open, true);
  assert.strictEqual(s2.H.drawerEl.hidden, false);
  assert.strictEqual(s2.H.activeTab, 'drawer');
  assert.strictEqual(s2.H.isRecording(), true);
  assert.strictEqual(s2.H.recordingId, recId);
  assert.strictEqual(s2.H.recParts.length, 1);
  assert.strictEqual(s2.H.timeline.length, 5); // 3 clicks + 1 fetch + 1 nav '/page2'
  assert.strictEqual(s2.H.timeline[4].type, 'nav');
  assert.strictEqual(s2.H.timeline[4].target, '/page2');
  assert.strictEqual(s2.H.recCount(), 55);
  assert.strictEqual(s2.H.perfEnabled(), true);
  const snap2 = s2.H.perfSnapshot();
  assert.strictEqual(snap2.long_tasks, 1);
  assert.strictEqual(snap2.fps, 50);
  assert.ok(snap2.fetch_count >= 1);
  assert.ok(snap2.window_ms >= 500);
  assert.ok(snap2.server && snap2.server.cpu_pct === 12);
  assert.strictEqual(s2.nodes['perf-bar'].hidden, false);
  assert.strictEqual(s2.nodes['session-cont'].hidden, false);
  assert.ok(s2.nodes['session-cont'].textContent.includes('Resumed from /page1'));
  assert.ok(s2.nodes['session-cont'].textContent.includes(recId));
  assert.ok(s2.nodes['session-cont'].textContent.includes('Perf'));
  assert.ok(s2.nodes.dstatus.textContent.includes('Resumed from /page1'));

  // Idempotency: hydrating again or double-registering unload never duplicates listeners
  const unloadBefore = (s2.winListeners.pagehide || []).length;
  assert.strictEqual(unloadBefore, 1);
  assert.strictEqual(s2.H.hydrateRecording(), false);
  s2.H.registerSessionFlusher('perf', () => {});
  assert.strictEqual((s2.winListeners.pagehide || []).length, 1);

  // 3. SPA navigation stays unaffected in-memory
  s2.win.history.pushState({}, '', '/page2/sub');
  assert.strictEqual(s2.H.isRecording(), true);
  assert.strictEqual(s2.H.recCount(), 56);
  assert.strictEqual(s2.H.perfEnabled(), true);
  assert.strictEqual(s2.H.recParts.length, 1);

  // 4. Explicit Stop / Perf OFF / Save / Close clear sessionStorage & continuation badge
  s2.H.stop();
  let afterStop = JSON.parse(shared.getItem(SESSION_KEY));
  assert.strictEqual(afterStop.record, null);
  assert.strictEqual(s2.nodes['session-cont'].hidden, false);
  assert.strictEqual(s2.nodes['session-cont'].textContent, 'Resumed from /page1: Perf');
  s2.H.togglePerf(false);
  let afterPerfOff = JSON.parse(shared.getItem(SESSION_KEY));
  assert.strictEqual(afterPerfOff.perf, null);
  assert.strictEqual(s2.nodes['session-cont'].hidden, true);
  assert.strictEqual(s2.nodes['session-cont'].textContent, '');
  assert.strictEqual(s2.win.fetch, s2.origFetch); // wait: see unwrap order note if both active
  assert.strictEqual(s2.win.XMLHttpRequest.prototype.open, s2.origXhrOpen);
  assert.strictEqual(s2.win.XMLHttpRequest.prototype.send, s2.origXhrSend);

  s2.nodes.msg.value = 'Ready to save';
  await s2.H.logObservation('note', 'Ready to save');
  await flush();
  s2.H.toggleDrawer(false);
  s2.H.panelOpen = false;
  s2.H.setActiveTab('composer');
  assert.strictEqual(shared.getItem(SESSION_KEY), null);

  // 4b. Resumed Record with panelOpen=false still reopens panel with continuation indicator
  const closedPanelStore = makeSessionStorage();
  closedPanelStore.setItem(SESSION_KEY, JSON.stringify({
    v: 1,
    ui: { panelOpen: false, activeTab: 'composer', drawerOpen: false },
    record: { active: true, id: 'rec-closed1', t0: 10, window: {}, timeline: [], parts: [], lastPath: '/prev' },
    perf: null,
  }));
  const sc = bootHud({ sessionStorage: closedPanelStore, pathname: '/next' });
  assert.strictEqual(sc.H.panelOpen, true);
  assert.strictEqual(sc.nodes.card.hidden, false);
  assert.strictEqual(sc.nodes['session-cont'].hidden, false);
  assert.ok(sc.nodes['session-cont'].textContent.includes('Resumed from /prev'));
  assert.strictEqual(sc.H.drawerState.open, false);

  // 5. Corrupt JSON & wrong schema version degrade safely
  const badStore = makeSessionStorage();
  badStore.setItem(SESSION_KEY, '{not-json');
  const sb1 = bootHud({ sessionStorage: badStore });
  assert.strictEqual(sb1.H.isRecording(), false);
  assert.strictEqual(sb1.H.perfEnabled(), false);

  badStore.setItem(SESSION_KEY, JSON.stringify({ v: 999, record: { active: true, id: 'rec-old' } }));
  const sb2 = bootHud({ sessionStorage: badStore });
  assert.strictEqual(sb2.H.isRecording(), false);

  // 6. Forbidden keys are scrubbed from sessionStorage
  const scrubStore = makeSessionStorage();
  const ss = bootHud({ sessionStorage: scrubStore });
  ss.H.patchSession({ ui: { panelOpen: true, activeTab: 'composer', password: 'secret', authorization: 'Bearer x' } });
  const scrubbed = JSON.parse(scrubStore.getItem(SESSION_KEY));
  assert.strictEqual('password' in scrubbed.ui, false);
  assert.strictEqual('authorization' in scrubbed.ui, false);

  // 7. Throwing sessionStorage & getter fallback cleanly in-memory
  const throwingStore = makeSessionStorage({ throwMode: 'all' });
  const st = bootHud({ sessionStorage: throwingStore });
  const tr = st.H.record();
  assert.ok(tr && st.H.isRecording());
  st.H.log('click', '#safe');
  st.H.togglePerf(true);
  assert.strictEqual(st.H.perfEnabled(), true);
  st.H.togglePerf(false);
  st.H.stop();
  assert.strictEqual(st.H.isRecording(), false);

  const sg = bootHud({ defineThrowingGetter: true });
  assert.ok(sg.H.record());
  sg.H.stop();

  // 8. Extension tap_bundle() runs cleanly without hud_session_state.js
  const tapEvents = [];
  const tapDoc = {
    documentElement: makeEl('html', {}, {}),
    listeners: {},
    addEventListener(n, f) { (this.listeners[n] = this.listeners[n] || []).push(f); },
    removeEventListener(n, f) { this.listeners[n] = (this.listeners[n] || []).filter(x => x !== f); },
    dispatchEvent(ev) { tapEvents.push(JSON.parse(ev.detail)); },
  };
  const tapWin = {
    document: tapDoc,
    location: { href: 'http://app.example.test/p', origin: 'http://app.example.test', pathname: '/p', hash: '' },
    fetch: async () => ({ status: 200 }),
    Headers: class { constructor(i) { this.m = Object.assign({}, i || {}); } set(k, v) { this.m[k] = v; } },
    console: { error() {}, warn() {}, log() {} },
    history: { pushState() {}, replaceState() {} },
    addEventListener() {}, removeEventListener() {},
    CustomEvent: function (name, opts) { this.type = name; this.detail = opts.detail; },
  };
  vm.runInNewContext(tapBundle, { window: tapWin, document: tapDoc, Date, Math, Array, Object, String, Number, RegExp, Promise, JSON, URL, Uint8Array, encodeURIComponent, parseInt });
  tapDoc.listeners.__fhud_tap_control[0]({ detail: JSON.stringify({ cmd: 'start', rid: 'rec-abc123' }) });
  tapWin.console.error('boom');
  assert.strictEqual(tapEvents.length, 1);
  assert.strictEqual(tapEvents[0].type, 'console');
  tapDoc.listeners.__fhud_tap_control[0]({ detail: JSON.stringify({ cmd: 'stop' }) });

  // 9. Extension bridge.js starts tap automatically on a resumed MPA recording (and stays idle when not recording)
  if (bridgeSrc) {
    function runBridge(activeRid) {
      const sent = [], dispatched = [];
      const bDoc = {
        listeners: {},
        addEventListener(n, f) { (this.listeners[n] = this.listeners[n] || []).push(f); },
        dispatchEvent(ev) { dispatched.push(JSON.parse(ev.detail)); },
      };
      const bWin = {
        document: bDoc,
        __FRONTIER_HUD__: {
          recordingId: activeRid,
          recSnap: { console: true, verbose: true },
          isRecording: () => !!activeRid,
          record: () => activeRid || 'rec-new',
          stop: () => activeRid,
          perfSnapshot: () => ({}),
          unreachableText: () => '',
          log() {}, updateUi() {}, isPicking: () => false, exitPick() {},
          panelEl: { style: {} },
        },
      };
      const fakeChrome = {
        runtime: {
          sendMessage(msg) { sent.push(msg); return Promise.resolve({ ok: true }); },
          onMessage: { addListener() {} },
        },
      };
      vm.runInNewContext(bridgeSrc, {
        window: bWin, document: bDoc, chrome: fakeChrome, JSON, Object,
        CustomEvent: function (name, opts) { this.type = name; this.detail = opts.detail; },
      });
      return { sent, dispatched };
    }
    const idleB = runBridge(null);
    assert.strictEqual(idleB.sent.length, 0);
    const resumedB = runBridge('rec-resumed1');
    await flush();
    assert.strictEqual(resumedB.sent.length, 1);
    assert.strictEqual(resumedB.sent[0].type, 'tap');
    assert.strictEqual(resumedB.dispatched.length, 1);
    assert.strictEqual(resumedB.dispatched[0].cmd, 'start');
    assert.strictEqual(resumedB.dispatched[0].rid, 'rec-resumed1');
    assert.strictEqual(resumedB.dispatched[0].verbose, true);
  }

  // 10. Overlapping Record + Perf XHR wrapper rewiring across all start/stop orderings (S1)
  function sendXhr(inst, url) { const x = new inst.win.XMLHttpRequest(); x.open('GET', url); x.send(); return x; }
  function checkXhrOrder(first, second, stopFirst, stopSecond, survivor) {
    const inst = bootHud({ sessionStorage: makeSessionStorage(), pathname: '/xhr-order' });
    const ops = { startRec: () => inst.H.record(), startPerf: () => inst.H.togglePerf(true), endRec: () => inst.H.stop(), endPerf: () => inst.H.togglePerf(false) };
    const fetchCount = () => inst.H.timeline.filter(e => e.type === 'fetch').length;
    ops[first](); ops[second]();
    sendXhr(inst, '/api/both');
    assert.strictEqual(inst.counters.xhrOpenCalls, 1);
    assert.strictEqual(inst.counters.xhrSendCalls, 1);
    assert.strictEqual(inst.H.perfSnapshot().xhr_count, 1);
    assert.strictEqual(fetchCount(), 1);
    assert.ok(inst.counters.lastXhrHeaders['X-Debug-Recording-Id']);
    ops[stopFirst]();
    const recBefore = fetchCount(), perfBefore = inst.H.perfSnapshot().xhr_count;
    sendXhr(inst, '/api/after-first-stop');
    assert.strictEqual(inst.counters.xhrOpenCalls, 2);
    assert.strictEqual(inst.counters.xhrSendCalls, 2);
    assert.strictEqual(inst.H.perfSnapshot().xhr_count, perfBefore + (survivor === 'perf' ? 1 : 0));
    assert.strictEqual(fetchCount(), recBefore + (survivor === 'rec' ? 1 : 0));
    assert.strictEqual(!!inst.counters.lastXhrHeaders['X-Debug-Recording-Id'], survivor === 'rec');
    ops[stopSecond]();
    assert.strictEqual(inst.win.XMLHttpRequest.prototype.open, inst.origXhrOpen);
    assert.strictEqual(inst.win.XMLHttpRequest.prototype.send, inst.origXhrSend);
    sendXhr(inst, '/api/after-both-stop');
    assert.strictEqual(inst.counters.xhrOpenCalls, 3);
    assert.strictEqual(inst.counters.xhrSendCalls, 3);
    assert.strictEqual(inst.counters.lastXhrHeaders['X-Debug-Recording-Id'], undefined);
  }
  checkXhrOrder('startRec', 'startPerf', 'endRec', 'endPerf', 'perf');
  checkXhrOrder('startPerf', 'startRec', 'endPerf', 'endRec', 'rec');
  checkXhrOrder('startRec', 'startPerf', 'endPerf', 'endRec', 'rec');
  checkXhrOrder('startPerf', 'startRec', 'endRec', 'endPerf', 'perf');

  // 10b. MPA reload hydration order: Record hydrates before Perf, then Stop Record keeps Perf XHR intact
  const mpaXhrStore = makeSessionStorage();
  mpaXhrStore.setItem(SESSION_KEY, JSON.stringify({
    v: 1, ui: { panelOpen: true, activeTab: 'composer', drawerOpen: false },
    record: { active: true, id: 'rec-xhr01', t0: 10, window: {}, timeline: [], parts: [], lastPath: '/p1' },
    perf: { on: true, startedAt: 10, longTasks: 0, ltTotalMs: 0, ltMaxMs: 0, fetchLat: [], fetchCount: 0, xhrLat: [], xhrCount: 0, wsCount: 0, wsHits: [] },
  }));
  const xm = bootHud({ sessionStorage: mpaXhrStore, pathname: '/p2' });
  assert.strictEqual(xm.H.isRecording(), true);
  assert.strictEqual(xm.H.perfEnabled(), true);
  xm.H.stop();
  sendXhr(xm, '/api/hydrated-perf-only');
  assert.strictEqual(xm.H.perfSnapshot().xhr_count, 1);
  assert.strictEqual(xm.counters.lastXhrHeaders['X-Debug-Recording-Id'], undefined);
  xm.H.togglePerf(false);
  assert.strictEqual(xm.win.XMLHttpRequest.prototype.open, xm.origXhrOpen);
  assert.strictEqual(xm.win.XMLHttpRequest.prototype.send, xm.origXhrSend);

  // 11. Hydrating a full 250-event recording across a path change stops cleanly without overwriting status (S2)
  const fullStore = makeSessionStorage(), fullDraft = makeSessionStorage();
  const makeEvs = (p, n) => Array.from({ length: n }, (_, i) => ({ t: i, type: 'click', target: `#p${p}-${i}` }));
  const fullParts = [1, 2, 3, 4].map(n => ({ id: n === 1 ? 'rec-full1' : `rec-full1-p${n}`, group: 'rec-full1', part: n, window: {}, timeline: makeEvs(n, 50) }));
  fullStore.setItem(SESSION_KEY, JSON.stringify({ v: 1, ui: { panelOpen: true, activeTab: 'composer', drawerOpen: false }, record: { active: true, id: 'rec-full1', t0: 10, window: {}, timeline: makeEvs(5, 50), parts: fullParts, lastPath: '/p1' }, perf: null }));
  const sf = bootHud({ sessionStorage: fullStore, localStorage: fullDraft, pathname: '/p2' });
  assert.strictEqual(sf.H.isRecording(), false); assert.strictEqual(sf.H.recordingId, null); assert.strictEqual(sf.H.allPendingTraces().length, 5);
  assert.strictEqual(sf.H.finished.window.full, true); assert.strictEqual(sf.H.loadSessionRecord(), null); assert.strictEqual(sf.nodes['session-cont'].hidden, true);
  assert.ok(sf.nodes.status.textContent.includes('Stopped rec-full1 (250 events in 5 parts): the recording is full'));
  assert.strictEqual(JSON.parse(fullDraft.getItem('frontier_hud_composer_draft_v1:http://app.example.test')).pendingTraces.length, 5);
  assert.strictEqual(sf.win.fetch, sf.origFetch); assert.strictEqual(sf.win.XMLHttpRequest.prototype.open, sf.origXhrOpen); assert.strictEqual(sf.win.XMLHttpRequest.prototype.send, sf.origXhrSend);
  assert.strictEqual(sf.H.hydrateRecording(), false);
  console.log('OK');
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
