/* Node VM driver for OBS-052: a full recording continues in parts, and each part is saved in its own request.
   The fake store keeps traces by recording_id, refuses more than `limit` of them, and merges the same message like the real one. */
const vm = require('vm'), fs = require('fs');
const bundle = fs.readFileSync(process.argv[2], 'utf8');
const NODES = ['card', 'kind', 'msg', 'status', 'chips', 'rec', 'title', 'log', 'cancel-edit', 'pending-shots', 'saved-shots'];
const DRAFT = 'frontier_hud_composer_draft_v1:http://example.test';
const flush = async () => { for (let i = 0; i < 30; i++) await new Promise(r => setImmediate(r)); };
class FakeHeaders { constructor(i) { this.m = Object.assign({}, (i && i.m) || i || {}); } set(k, v) { this.m[k] = v; } }

function makeEl(tag, doc) {
  return { tagName: tag.toUpperCase(), attrs: {}, style: {}, nodeType: 1, value: '', parentNode: null, hidden: false, textContent: '', innerHTML: '', className: '', listeners: {},
    getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }, setAttribute(k, v) { this.attrs[k] = String(v); },
    addEventListener(t, fn) { (this.listeners[t] = this.listeners[t] || []).push(fn); }, removeEventListener() {}, appendChild(c) { c.parentNode = this; return c; },
    removeChild(c) { return c; }, getRootNode: () => doc, getBoundingClientRect: () => ({ left: 0, top: 0, width: 10, height: 10 }),
    closest() { return null; }, querySelector() { return null; }, querySelectorAll: () => [] };
}
function makeStore() {
  const s = { entries: [], calls: [], limit: 10, refuse: null, down: null, onPatch: null };
  const reply = (status, body) => Promise.resolve({ status, json: () => Promise.resolve(JSON.parse(JSON.stringify(body))) });
  const add = body => {
    const old = s.entries.find(e => e.message === body.message);
    if (old) { if (!old.traces.length) old.traces = (body.traces || []).slice(); return reply(200, { id: old.id, deduplicated: true }); }
    s.entries.push({ id: 'OBS-00' + (s.entries.length + 1), kind: body.kind, message: body.message, elements: body.elements || [], traces: (body.traces || []).slice() });
    return reply(201, { id: s.entries[s.entries.length - 1].id, deduplicated: false });
  };
  s.handle = (method, url, body) => {
    s.calls.push({ method, traces: body ? (body.traces || (body.add_trace ? [body.add_trace] : [])).map(t => t.recording_id) : [] });
    if (method === 'POST') return add(body);
    const e = s.entries.find(x => x.id === url.split('/').pop()), t = body && body.add_trace;
    if (!e) return reply(200, { observations: [], count: 0 });
    if (t) {
      if (s.onPatch) s.onPatch(t);
      if (s.down === t.recording_id) return Promise.reject(new TypeError('Failed to fetch'));
      const others = e.traces.filter(x => x.recording_id !== t.recording_id);
      if (s.refuse === t.recording_id || others.length >= s.limit) return reply(400, { message: 'an observation holds at most 10 traces' });
      e.traces = others.concat([t]);
    }
    if (body && body.message) e.message = body.message;
    return reply(200, e);
  };
  return s;
}
function boot(store, opts) {
  const saved = new Map(), clock = { now: 0, timers: [] }, live = {}, nodes = {}, sent = [];
  if (opts) saved.set('frontier-hud-record-options', JSON.stringify(opts));
  const doc = { defaultView: null, querySelector: () => null, querySelectorAll: () => [], addEventListener() {}, removeEventListener() {} };
  NODES.forEach(k => { nodes[k] = makeEl('div', doc); }); nodes.kind.value = 'note'; nodes.card.hidden = true;
  doc.createElement = t => { const el = makeEl(t, doc); el.querySelector = q => nodes[(q.match(/^\[data-a=([a-z-]+)\]$/) || [])[1]] || null; return el; };
  doc.documentElement = makeEl('html', doc); doc.body = makeEl('body', doc);
  class PO { constructor(cb) { this.cb = cb; } observe(o) { live[o.type] = this; } takeRecords() { return []; } disconnect() {} }
  PO.supportedEntryTypes = ['resource'];
  const win = { __FRONTIER_DEBUG__: true, document: doc, innerWidth: 1000, innerHeight: 800, URL, Headers: FakeHeaders, PerformanceObserver: PO, performance: { now: () => clock.now },
    localStorage: { getItem: k => (saved.has(k) ? saved.get(k) : null), setItem(k, v) { saved.set(k, String(v)); }, removeItem(k) { saved.delete(k); } },
    location: { pathname: '/app/page', hash: '', href: 'http://example.test/app/page', origin: 'http://example.test' }, console: { error() {}, warn() {}, log() {} },
    history: { pushState() {}, replaceState() {} }, CSS: { escape: x => x }, addEventListener() {}, removeEventListener() {}, crypto: require('crypto').webcrypto,
    requestAnimationFrame: () => 1, cancelAnimationFrame() {}, setTimeout: (fn, ms) => { if (!ms) clock.timers.push(fn); return 1; }, clearTimeout() {},
    fetch: (url, o) => {
      if (String(url).indexOf('/app/') === 0) { sent.push(o.headers && o.headers.m['X-Debug-Recording-Id']); return Promise.resolve({ status: 200 }); }
      return store.handle(o.method || 'GET', String(url), o.body && JSON.parse(o.body));
    } };
  const pageFetch = win.fetch;
  vm.runInNewContext(bundle, { window: win });
  const H = win.__FRONTIER_HUD__;
  const s = { H, win, nodes, sent, live, clock, saved, says: () => nodes.status.textContent, untouched: () => win.fetch === pageFetch };
  s.clicks = (n, from) => { for (let i = 0; i < n; i++) H.log('click', '#b' + ((from || 0) + i)); };
  s.recording = n => { const id = H.record(); s.clicks(n); H.stop(); return id; };
  s.pending = () => H.allPendingTraces().map(t => t.id);
  s.log = async text => { s.nodes.msg.value = text; const res = await H.logObservation('note', text); await flush(); return res; };
  return s;
}
const shape = list => list.map(t => ({ id: t.recording_id || t.id, group: t.group, part: t.part, n: t.timeline.length, first: t.timeline[0].target, full: !!(t.window && t.window.full) }));
const writes = store => store.calls.filter(c => c.method !== 'GET').map(c => c.method + ' ' + c.traces.join('+'));

async function recordCases(out) {
  let store = makeStore(), s = boot(store), H = s.H, id = s.recording(50);
  out.fifty = { keys: Object.keys(H.pendingTraces[0]).sort(), says: s.says().replace(id, 'ID') };
  await s.log('fifty');
  out.fifty.writes = writes(store).map(w => w.replace(id, 'ID')); out.fifty.stored = Object.keys(store.entries[0].traces[0]).sort();

  // 51 events: two parts, one clock, the plain ID in every request header.
  store = makeStore(); s = boot(store); H = s.H; id = H.record(); s.clicks(50);
  H.t0 -= 5000; await s.win.fetch('/app/x'); await flush();
  await s.win.fetch('/app/x'); H.timeline.pop(); H.updateUi();
  out.live = { header: s.sent.every(h => h === id), recordingId: H.recordingId === id, button: s.nodes.rec.textContent, chip: s.nodes.chips.innerHTML.includes(id + ' (51)') };
  H.stop();
  const [p1, p2] = H.pendingTraces;
  out.two = { shape: shape(H.pendingTraces), id, says: s.says(), later: p2.timeline[0].t >= 5000, sameStart: p1.window.started_at === p2.window.started_at, types: p2.window.types, stopped: !!(p1.window.stopped_at && p2.window.stopped_at) };
  await s.log('');
  Object.assign(out.two, { writes: writes(store), stored: shape(store.entries[0].traces), message: store.entries[0].message, left: s.pending(), saved: s.says() });

  // 251 events: five full parts, then the recording stops by itself.
  s = boot(makeStore()); H = s.H; id = H.record(); s.clicks(250); out.full = { id, still: H.isRecording() };
  s.clicks(1, 250);
  Object.assign(out.full, { after: H.isRecording(), restored: s.untouched(), shape: shape(H.pendingTraces), says: s.says(), last: H.finished.timeline[49].target });
  s.clicks(3); out.full.total = H.pendingTraces.reduce((n, t) => n + t.timeline.length, 0);
  H.record(); H.log('click', '#fresh'); H.stop(); out.full.next = shape([H.finished])[0];

  // The request of the last click of part 1 ends in part 2; the last click of part 5 gets its timing too.
  s = boot(makeStore(), { perf: true }); H = s.H; H.record();
  const request = (name, at) => s.live.resource.cb({ getEntries: () => [{ name: 'http://example.test' + name, startTime: at, duration: 700, initiatorType: 'fetch' }] });
  for (let i = 0; i < 250; i++) {
    s.clock.now = (i + 1) * 5000; H.log('click', '#c' + i); s.clock.timers.splice(0).forEach(f => f());
    if (i === 50) request('/app/early', 50 * 5000 + 1);
  }
  request('/app/late', 250 * 5000 + 1); H.log('nav', '/app/next');
  out.timing = { first: H.pendingTraces[0].timeline[49].perf.name, last: H.pendingTraces[4].timeline[49].perf.name, windows: H.pendingTraces.map(t => t.window.timing) };
  out.menu = H.recMenuHtml();
}

async function refusedCases(out) {
  // The store refuses part 3 of 4: the stored entry opens again with what is left, and Save sends only that.
  let store = makeStore(), s = boot(store), H = s.H, id;
  H.addPick({ selector: '#a' }); id = s.recording(160); store.refuse = id + '-p3';
  const res = await s.log('my note');
  out.refused = { id, http: res.http, stored: store.entries[0].traces.map(t => t.recording_id), pending: s.pending(), says: s.says(), editing: H.editingId, msg: s.nodes.msg.value,
    picks: H.picks.map(p => p.selector), chips: H.editTraces.map(t => t.count), draft: JSON.parse(s.saved.get(DRAFT)).pendingTraces.map(t => t.id) };
  await s.log('my note'); out.retryFails = { pending: s.pending(), editing: H.editingId, says: s.says() };
  store.refuse = null; store.calls.length = 0; await s.log('my note');
  out.retry = { writes: writes(store), stored: store.entries[0].traces.map(t => t.part), pending: s.pending(), editing: H.editingId, entries: store.entries.length };

  // An edit where a later part fails says which ones; a store that goes away counts as not saved.
  H.openInComposer({ id: 'OBS-001', kind: 'note', message: 'my note', traces: [] }); id = s.recording(110); store.down = id + '-p2';
  await s.log('my note'); out.edit = { id, says: s.says(), pending: s.pending(), editing: H.editingId };

  // A card parked earlier comes back after the retry, not instead of it.
  store = makeStore(); store.entries.push({ id: 'OBS-001', kind: 'note', message: 'old', elements: [], traces: [] }); s = boot(store); H = s.H;
  s.nodes.msg.value = 'parked words'; H.openInComposer({ id: 'OBS-001', kind: 'note', message: 'old' }); H.editingId = null;
  id = s.recording(60); store.refuse = id + '-p2'; await s.log('new');
  out.parked = { editing: H.editingId, pending: s.pending().length, msg: s.nodes.msg.value };
  store.refuse = null; await s.log('new'); out.parked.back = s.nodes.msg.value;

  // "Log and start linked" does not open the follow-up over the parts that are left.
  store = makeStore(); s = boot(store); H = s.H; id = s.recording(60); store.refuse = id + '-p2'; s.nodes.msg.value = 'link'; await H.logAndLink(); await flush();
  out.link = { editing: H.editingId, related: H.pendingRelated.length, says: s.says(), id };
}

async function repeatCases(out) {
  // The same note twice: one entry with both recordings. Over the limit of the store nothing goes away in silence.
  let store = makeStore(), s = boot(store), H = s.H;
  const a = s.recording(2); await s.log('same');
  const b = s.recording(60); await s.log('same');
  out.same = { entries: store.entries.length, stored: store.entries[0].traces.map(t => t.recording_id), want: [a, b, b + '-p2'], says: s.says() };
  store.limit = 3; const c = s.recording(1); await s.log('same');
  out.sameFull = { c, pending: s.pending(), editing: H.editingId, says: s.says() };

  // A reload between two parts: the draft still holds what was not stored yet.
  store = makeStore(); s = boot(store); H = s.H; s.recording(120);
  let atThird = null;
  store.onPatch = t => { if (t.part === 3) atThird = JSON.parse(s.saved.get(DRAFT)).pendingTraces.map(x => x.part); };
  await s.log('reload'); out.reload = { atThird, after: s.saved.get(DRAFT) || null };
}

(async () => {
  const out = {};
  await recordCases(out); await refusedCases(out); await repeatCases(out);
  process.stdout.write(JSON.stringify(out));
  process.exit(0); /* the HUD's request poll keeps a timer alive */
})().catch(e => { process.stderr.write(String(e && e.stack || e)); process.exit(1); });
