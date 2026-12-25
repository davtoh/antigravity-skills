/* Node VM driver for OBS-020: Record options, per-type timeline limits, network method/reason, console levels. */
const vm = require('vm'), fs = require('fs');
const bundle = fs.readFileSync(process.argv[2], 'utf8');
const flush = async () => { for (let i = 0; i < 12; i++) await new Promise(r => setImmediate(r)); };
function makeEl(tag, attrs) {
  return { tagName: tag.toUpperCase(), attrs: Object.assign({}, attrs || {}), children: [], style: {}, nodeType: 1, value: '', parentNode: null,
    hidden: false, checked: false, disabled: false, textContent: '', innerHTML: '', className: '', listeners: {},
    getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }, setAttribute(k, v) { this.attrs[k] = String(v); },
    addEventListener(t, fn) { (this.listeners[t] = this.listeners[t] || []).push(fn); }, removeEventListener() {},
    appendChild(c) { this.children.push(c); c.parentNode = this; return c; }, removeChild(c) { return c; },
    getRootNode() { return fakeDoc; }, getBoundingClientRect: () => ({ left: 0, top: 0, width: 10, height: 10 }), closest() { return null; },
    querySelector() { return null; }, querySelectorAll() { return []; } };
}
const fakeDoc = { documentElement: makeEl('html'), body: makeEl('body'), defaultView: null, createElement: t => makeEl(t),
  querySelector() { return null; }, querySelectorAll() { return []; }, addEventListener() {}, removeEventListener() {} };
function makeStorage(seed) {
  const m = Object.assign({}, seed || {});
  return { m, getItem: k => (k in m ? m[k] : null), setItem(k, v) { m[k] = String(v); }, removeItem(k) { delete m[k]; } };
}
class FakeHeaders { constructor(i) { this.m = Object.assign({}, (i && i.m) || i || {}); } set(k, v) { this.m[k] = v; } }
class FakeXhr {
  constructor() { this.listeners = {}; this.status = 0; this.headers = {}; }
  addEventListener(t, fn) { (this.listeners[t] = this.listeners[t] || []).push(fn); }
  fire(t) { (this.listeners[t] || []).forEach(fn => fn()); }
  setRequestHeader(k, v) { this.headers[k] = v; }
}
FakeXhr.prototype.open = function () {};
FakeXhr.prototype.send = function () {};
const sent = [];
const reply = (status, body) => Promise.resolve({ status, json: () => Promise.resolve(body) });
function boot(seed) {
  const storage = makeStorage(seed);
  const origWarn = () => {}, origLog = () => {};
  const heard = {}; // window listeners by type
  const win = { __FRONTIER_DEBUG__: true, document: fakeDoc, innerWidth: 1000, innerHeight: 800, URL, Headers: FakeHeaders, XMLHttpRequest: FakeXhr,
    location: { pathname: '/app/page', hash: '', href: 'http://example.test/app/page', origin: 'http://example.test' },
    console: { error() {}, warn: origWarn, log: origLog }, history: { pushState() {}, replaceState() {} }, CSS: { escape: s => s },
    addEventListener(t, fn) { (heard[t] = heard[t] || []).push(fn); }, removeEventListener(t, fn) { heard[t] = (heard[t] || []).filter(f => f !== fn); },
    crypto: require('crypto').webcrypto, requestAnimationFrame: () => 1, cancelAnimationFrame() {},
    setTimeout, localStorage: storage,
    fetch: (url, opts) => {
      if (String(url).indexOf('/app/') === 0) sent.push({ url, headers: opts && opts.headers && opts.headers.m });
      if (url === '/app/fail') return Promise.reject(Object.assign(new Error('stop'), { name: 'AbortError' }));
      if (url === '/app/down') return Promise.reject(new TypeError('Failed to fetch'));
      if (url === '/app/bad') return reply(500, {});
      return reply(200, { observations: [], count: 0 });
    } };
  vm.runInNewContext(bundle, { window: win });
  return { win, H: win.__FRONTIER_HUD__, storage, origWarn, origLog, heard };
}

(async () => {
  const out = {};
  // Saved options load; junk keys and non-boolean values are ignored.
  let s = boot({ 'frontier-hud-record-options': JSON.stringify({ nav: false, verbose: 'yes', bogus: true }) });
  out.loaded = Object.assign({}, s.H.recOpts);
  out.setOk = s.H.setRecOption('verbose', true);
  out.saved = JSON.parse(s.storage.m['frontier-hud-record-options']);
  s.H.setRecOption('verbose', false);

  // Navigation off: nav events are dropped, window.types says what was on, and the box is locked while recording.
  const boxes = ['click', 'network', 'console', 'verbose', 'nav'].map(k => makeEl('input', { 'data-rt': k }));
  const panel = makeEl('div'); panel.querySelectorAll = () => boxes;
  s.H.record();
  s.H.syncRecMenu(panel);
  out.locked = boxes.map(b => b.disabled);
  out.lockedSet = s.H.setRecOption('nav', true);
  s.H.log('click', '#a');
  s.H.log('nav', '/app/other');
  for (let i = 0; i < 60; i++) s.win.console.error('boom ' + i);
  for (let i = 0; i < 20; i++) s.H.log('fetch', '/app/x' + i, { status: 200 });
  s.H.log('click', '#b');
  out.window = { types: s.H.window.types, levels: s.H.window.console_levels || null };
  const tl = s.H.recordedParts().reduce((all, p) => all.concat(p.timeline), []);
  out.counts = tl.reduce((m, e) => { m[e.type] = (m[e.type] || 0) + 1; return m; }, {});
  out.first = tl[0].target; out.last = tl[tl.length - 1].target;
  out.consoleKept = tl.filter(e => e.type === 'console').map(e => e.target)[0];
  out.ordered = tl.every((e, i) => i === 0 || e.t >= tl[i - 1].t);
  out.errorLevel = tl.find(e => e.type === 'console').level;
  out.warnUntouched = s.win.console.warn === s.origWarn;
  s.H.stop();
  s.H.syncRecMenu(panel);
  out.unlocked = boxes.map(b => b.disabled);

  // Network: method and failure reason, the correlation header even with Network off, never a body.
  s = boot({ 'frontier-hud-record-options': JSON.stringify({ network: true, verbose: true }) });
  s.H.record();
  const rid = s.H.recordingId;
  await s.win.fetch('/app/bad', { method: 'post', body: 'secret=1' }).catch(() => {});
  await s.win.fetch('/app/fail').catch(() => {});
  await s.win.fetch('/app/down').catch(() => {});
  const x = new s.win.XMLHttpRequest(); x.open('PUT', '/app/xhr'); x.send(); x.fire('timeout'); x.fire('loadend');
  s.win.console.warn('careful'); s.win.console.log('hello');
  try { s.win.console.log(Symbol('x'), Object.create(null)); out.oddArgs = 'ok'; } catch (e) { out.oddArgs = String(e); }
  await flush();
  out.net = s.H.timeline.filter(e => e.type === 'fetch').map(e => ({ target: e.target, method: e.method, status: e.status, reason: e.reason || null, body: 'body' in e }));
  out.levels = s.H.timeline.filter(e => e.type === 'console').map(e => e.level);
  out.verboseWindow = s.H.window.console_levels;
  out.xhrHeader = x.headers['X-Debug-Recording-Id'] === rid;
  s.H.stop();
  out.restored = s.win.console.warn === s.origWarn && s.win.console.log === s.origLog;

  // Unhandled rejections: one error event each, whatever the reason is, and only while recording.
  s = boot();
  const listening = () => (s.heard.unhandledrejection || []).length;
  out.listening = { before: listening() };
  s.H.record();
  out.listening.during = listening();
  [new Error('x'), undefined, {}, Symbol('s'), Object.create(null), 'y'.repeat(500)].forEach(reason =>
    (s.heard.unhandledrejection || []).forEach(fn => fn({ type: 'unhandledrejection', reason })));
  out.rejections = s.H.timeline.filter(e => e.type === 'error').map(e => e.target);
  s.H.stop();
  out.listening.after = listening();

  // Network off: requests still carry the recording id, but no fetch event is kept.
  s = boot({ 'frontier-hud-record-options': JSON.stringify({ network: false }) });
  sent.length = 0;
  s.H.record();
  const rid2 = s.H.recordingId;
  await s.win.fetch('/app/quiet');
  await flush();
  out.quiet = { kept: s.H.timeline.filter(e => e.type === 'fetch').length, header: (sent[0].headers || {})['X-Debug-Recording-Id'] === rid2 };
  s.H.stop();
  out.menu = s.H.recMenuHtml();
  process.stdout.write(JSON.stringify(out));
  process.exit(0); /* the HUD's request poll keeps a timer alive */
})().catch(e => { process.stderr.write(String(e && e.stack || e)); process.exit(1); });
