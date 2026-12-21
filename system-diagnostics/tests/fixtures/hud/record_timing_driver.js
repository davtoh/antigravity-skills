/* Node VM driver for OBS-034: click timing from fake PerformanceObserver entries and a fake clock. */
const vm = require('vm'), fs = require('fs');
const bundle = fs.readFileSync(process.argv[2], 'utf8');
const el = () => ({ style: {}, nodeType: 1, addEventListener() {}, removeEventListener() {}, setAttribute() {}, getAttribute() { return null; }, appendChild(c) { return c; },
  querySelector() { return null; }, querySelectorAll() { return []; }, getBoundingClientRect: () => ({ left: 0, top: 0, width: 1, height: 1 }) });
const doc = { documentElement: el(), body: el(), createElement: el, querySelector() { return null; }, querySelectorAll() { return []; }, addEventListener() {}, removeEventListener() {} };
function boot(opts, types) {
  const clock = { now: 0, timers: [] }, live = {};
  class PO {
    constructor(cb) { this.cb = cb; this.queue = []; }
    observe(o) { this.type = o.type; live[o.type] = this; }
    takeRecords() { const q = this.queue; this.queue = []; return q; }
    disconnect() { delete live[this.type]; }
  }
  PO.supportedEntryTypes = types || ['event', 'long-animation-frame', 'resource'];
  const win = { __FRONTIER_DEBUG__: true, document: doc, innerWidth: 1000, innerHeight: 800, URL, Headers: class {}, PerformanceObserver: PO, performance: { now: () => clock.now },
    location: { pathname: '/app/page', hash: '', href: 'http://example.test/app/page', origin: 'http://example.test' }, console: { error() {}, warn() {}, log() {} },
    history: { pushState() {}, replaceState() {} }, CSS: { escape: s => s }, addEventListener() {}, removeEventListener() {}, crypto: require('crypto').webcrypto,
    requestAnimationFrame: () => 1, cancelAnimationFrame() {}, setTimeout: (fn, ms) => { if (!ms) clock.timers.push(fn); return 1; }, clearTimeout() {},
    localStorage: { getItem: k => (k === 'frontier-hud-record-options' ? JSON.stringify(opts) : null), setItem() {}, removeItem() {} },
    fetch: () => Promise.resolve({ status: 200, json: () => Promise.resolve({ observations: [], count: 0 }) }) };
  vm.runInNewContext(bundle, { window: win });
  const H = win.__FRONTIER_HUD__;
  return { H, live, clock,
    // A click at `at` whose handlers run until `done`.
    click(sel, at, done) { clock.timers = []; clock.now = at; H.log('click', sel); clock.now = done; clock.timers.forEach(f => f()); },
    push(type, entry, queued) { const po = live[type]; if (queued) po.queue.push(entry); else po.cb({ getEntries: () => [entry] }); } };
}
const script = (start, duration, more) => Object.assign({ startTime: start, duration, invoker: 'BUTTON#save.onclick', sourceFunctionName: 'slowSave', sourceURL: 'https://cdn.example.test/js/app.js?key=abc', forcedStyleAndLayoutDuration: 0 }, more || {});
const frame = (start, duration, scripts) => ({ startTime: start, duration, scripts: scripts || [] });
const req = (name, start, duration, type) => ({ name: 'http://example.test' + name, startTime: start, duration, initiatorType: type || 'fetch' });
const perf = s => s.H.timeline.filter(e => e.type === 'click').map(e => e.perf || null);

const out = {};
let s = boot({ perf: true });
s.H.record();
out.timing = s.H.window.timing;
// 1: a slow handler, the request it sent, an own HUD request and an image that must not count.
s.click('#save', 1000, 1300);
s.push('long-animation-frame', frame(999, 320, [script(1000, 300, { forcedStyleAndLayoutDuration: 40 })]));
s.push('event', { name: 'pointerup', processingStart: 999, processingEnd: 1300, duration: 999 });
s.push('event', { name: 'click', processingStart: 1000, processingEnd: 1300, duration: 304 });
s.push('resource', req('/api/diagnostics/observations', 1200, 9000));
s.push('resource', req('/pic.png', 1200, 9000, 'img'));
s.push('resource', req('/app/save?token=abc', 1299, 200));
// 2: a fast click that sends a slow request; the entry is still queued at Stop.
s.click('#load', 5000, 5002);
s.push('resource', req('/app/load', 5001, 1500), true);
// 3: slow handler, then a long poll that starts after it: the handler stays the slowest step.
s.click('#poll', 9000, 9100);
s.push('long-animation-frame', frame(9000, 110, [script(9000, 100, { sourceFunctionName: '', invoker: 'IMG[src=https://example.test/a.png?sig=abc].onload', sourceURL: 'data:text/javascript,secret' })]));
s.push('resource', req('/app/poll', 9300, 30000));
// 4: rendering, and work that belongs to the next click.
s.click('#grid', 12000, 12010);
s.push('long-animation-frame', frame(12000, 340, [script(12000, 10)]));
s.click('#next', 12500, 12501);
s.push('resource', req('/app/next', 12500, 700));
// 5: nothing measured.
s.click('#quiet', 20000, 20001);
// 6: too late to be linked.
s.click('#late', 30000, 30001);
s.push('resource', req('/app/late', 31500, 700));
s.H.applyTracesToRecord({});
out.midway = perf(s)[1].name; // a save while recording already has the timing
s.H.stop();
out.perf = perf(s);
out.stopped = Object.keys(s.live).length;
const done = s.H.finished;
out.label = s.H.traceSlowLabel(done); out.title = s.H.traceSlowTitle(done); out.chip = s.H.pendingTraceChips();
out.serverLabel = s.H.traceSlowLabel({ slow: [{ target: '#a', step: '<b>x', ms: 5, name: 'n' }] });
out.noLabel = s.H.traceSlowLabel({ timeline: [{ type: 'click', target: '#a' }] });
out.menu = s.H.recMenuHtml();

// Review cases: later, longer work must not hide a slow click; 1200 polls must not push out an early click.
s = boot({ perf: true }); s.H.record();
s.click('#a', 1000, 1100);
s.push('long-animation-frame', frame(1000, 110, [script(1000, 100)]));
s.push('long-animation-frame', frame(1600, 310, [script(1600, 300, { sourceFunctionName: 'poller', sourceURL: '' })]));
s.click('#b', 5000, 5010);
s.push('long-animation-frame', frame(5000, 340, [script(5000, 10)]));
s.push('long-animation-frame', frame(5600, 410, [script(5600, 10)]));
s.click('#c', 9000, 9001);
s.push('resource', req('/app/first', 9000, 1500));
for (let i = 0; i < 1200; i++) s.push('resource', req('/app/tick', 11000 + i * 1000, 5));
s.click('#d', 2000000, 2000001);
s.push('long-animation-frame', frame(2000000, 60, [script(2000000, 55, { sourceURL: '' })]));
s.H.stop(); out.review = perf(s);
// Chrome gives the raw src attribute, quoted.
s = boot({ perf: true }); s.H.record(); out.invokers = [];
['IMG[src="/pic.png?sig=abc"].onerror', 'IMG[src="data:image/svg+xml,<svg a secret b>"].onload', 'IMG[src="/x.png?sig=abc', 'https://cdn.example.test/js/app.js?key=abc', 'DIV#root.onclick'].forEach((invoker, i) => {
  s.click('#i' + i, 5000 * (i + 1), 5000 * (i + 1) + 100);
  s.push('long-animation-frame', frame(5000 * (i + 1), 110, [script(5000 * (i + 1), 100, { sourceFunctionName: '', invoker })]));
});
s.H.stop(); out.invokers = perf(s).map(p => p.name);

s = boot({ perf: false }); s.H.record(); out.offObservers = Object.keys(s.live).length; out.offWindow = 'timing' in s.H.window; s.H.stop();
s = boot({ perf: true, click: false }); s.H.record(); out.noClicksObservers = Object.keys(s.live).length; s.H.stop();
s = boot({ perf: true }, ['resource']); s.H.record(); out.partial = s.H.window.timing; s.H.stop();
s = boot({ perf: true }, []); s.H.record(); s.click('#a', 1, 2); s.H.stop(); out.unsupported = perf(s);
process.stdout.write(JSON.stringify(out));
process.exit(0);
