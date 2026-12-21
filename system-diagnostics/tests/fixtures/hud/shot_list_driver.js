/* Node VM driver for OBS-007 (UI half): every capture adds a shot (per-shot thumbnails), the drawer lists each shot, its x only marks (OBS-031), and deleteShot calls DELETE. */
const vm = require('vm'), fs = require('fs');
const bundle = fs.readFileSync(process.argv[2], 'utf8');
function makeEl(tag) {
  return { tagName: tag.toUpperCase(), attrs: {}, children: [], style: {}, nodeType: 1, value: '', parentNode: null, hidden: false,
    textContent: '', innerHTML: '', className: '', listeners: {}, getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; },
    setAttribute(k, v) { this.attrs[k] = String(v); }, addEventListener(t, fn) { (this.listeners[t] = this.listeners[t] || []).push(fn); },
    removeEventListener() {}, appendChild(c) { this.children.push(c); c.parentNode = this; return c; }, removeChild(c) { return c; },
    getRootNode() { return fakeDoc; }, getBoundingClientRect: () => ({ left: 0, top: 0, width: 10, height: 10 }), closest() { return null; },
    querySelector() { return null; }, querySelectorAll() { return []; } };
}
const fakeDoc = { documentElement: makeEl('html'), body: makeEl('body'), defaultView: null, createElement: makeEl,
  querySelector() { return null; }, querySelectorAll() { return []; }, addEventListener() {}, removeEventListener() {} };
const calls = [];
let nextN = 1, deleteStatus = 200;
function reply(status, body) { return Promise.resolve({ status, json: () => Promise.resolve(body) }); }
const win = { __FRONTIER_DEBUG__: true, document: fakeDoc, innerWidth: 1000, innerHeight: 800,
  location: { pathname: '/', href: 'http://x.test/', origin: 'http://x.test' }, console: { error() {} },
  history: { pushState() {}, replaceState() {} }, CSS: { escape: s => s }, addEventListener() {}, removeEventListener() {},
  crypto: require('crypto').webcrypto, requestAnimationFrame: () => 1, cancelAnimationFrame() {}, setTimeout,
  fetch: (url, opts) => {
    const method = (opts && opts.method) || 'GET';
    calls.push(method + ' ' + url);
    if (method === 'POST' && /\/screenshot$/.test(url)) return reply(201, { n: nextN++, tier: 1 });
    if (method === 'DELETE' && /\/screenshot\/\d+$/.test(url)) return reply(deleteStatus, deleteStatus === 200 ? { deleted: true } : { error: 'not_found', message: 'no such screenshot' });
    return reply(200, { observations: [], count: 0 });
  } };
vm.runInNewContext(bundle, { window: win });
const H = win.__FRONTIER_HUD__, out = {};
const settle = () => new Promise(r => setTimeout(r, 0)).then(() => new Promise(r => setTimeout(r, 0)));
let shot = 0;
H.capture = () => Promise.resolve({ png: 'data:image/png;base64,SHOT' + (++shot), tier: 1, size: { w: 1, h: 1 }, dpr: 1, failures: [], tag: 'html', rect: { x: 0, y: 0, w: 1, h: 1 } });

const status = makeEl('div');
H.drawerEl.querySelector = sel => (sel.indexOf('dstatus') >= 0 ? status : null);
function clickX(n) {
  const btn = { attrs: { 'data-da': 'remove-shot', 'data-id': 'OBS-001', 'data-n': String(n) }, getAttribute(k) { return this.attrs[k] || null; }, closest() { return this; } };
  H.drawerEl.listeners.click.forEach(fn => fn({ target: btn }));
}
const item = { id: 'OBS-001', screenshots: [{ n: 1, tier: 1, path: '.diagnostics/screenshots/OBS-001-1.png' }, { n: 2, tier: 1, path: '.diagnostics/screenshots/OBS-001-2.png' }, { n: 3, tier: 5, path: null, capture_failed: 'tier1: svg_decode_failed' }] };
const count = (h, s) => h.split(s).length - 1;

H.captureObservation({ id: 'OBS-001' }, true).then(() => H.captureObservation({ id: 'OBS-001' }, true)).then(() => {
  out.thumbsAfterTwo = Object.assign({}, H.capThumbs['OBS-001']);
  const open = H.drawerUi.renderShots(item, true), closed = H.drawerUi.renderShots(item, false);
  out.open = { chips: count(open, 'data-da="shot-chip"'), thumbs: count(open, 'data-da="shot-thumb"'), xs: count(open, 'data-da="remove-shot"'),
    tiers: count(open, '>T1<') + '/' + count(open, '>T5<'), noImage: count(open, '(no image)'), x2: open.indexOf('data-da="remove-shot" data-id="OBS-001" data-n="2"') >= 0 };
  out.closed = { chips: count(closed, 'data-da="shot-chip"'), xs: count(closed, 'data-da="remove-shot"') };
  out.none = H.drawerUi.renderShots({ id: 'OBS-002' }, true);
  calls.length = 0;
  clickX(1); /* OBS-031: the x only marks; Save sends deleteShot (test_observation_hud_shot_remove.py) */
  return settle();
}).then(() => {
  out.xCalls = calls.filter(c => c.indexOf('DELETE') === 0);
  return H.deleteShot('OBS-001', 1);
}).then(r => {
  out.deleteCalls = calls.filter(c => c.indexOf('DELETE') === 0);
  out.thumbsAfterDelete = Object.keys(H.capThumbs['OBS-001']);
  out.deleteHttp = r.http;
  deleteStatus = 404; calls.length = 0;
  return H.deleteShot('OBS-001', 2);
}).then(r => {
  out.failSays = r.http + ': ' + r.message;
  out.thumbsAfterFail = Object.keys(H.capThumbs['OBS-001']);
  console.log(JSON.stringify(out));
  process.exit(0);
});
