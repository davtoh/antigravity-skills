/* Node VM driver for OBS-037: an open card loads its stored previews once per shot; closed cards and placeholders ask for nothing. */
const vm = require('vm'), fs = require('fs');
const bundle = fs.readFileSync(process.argv[2], 'utf8');
function makeEl(tag) {
  return { tagName: tag.toUpperCase(), children: [], style: {}, nodeType: 1, value: '', hidden: false, textContent: '', innerHTML: '', className: '',
    getAttribute() { return null; }, setAttribute() {}, addEventListener() {}, removeEventListener() {}, appendChild(c) { this.children.push(c); return c; },
    getBoundingClientRect: () => ({ left: 0, top: 0, width: 10, height: 10 }), closest() { return null; },
    querySelector() { return null; }, querySelectorAll() { return []; } };
}
const fakeDoc = { documentElement: makeEl('html'), body: makeEl('body'), defaultView: null, createElement: makeEl,
  querySelector() { return null; }, querySelectorAll() { return []; }, addEventListener() {}, removeEventListener() {} };
let calls = [], answer = null;
const reply = (status, body) => Promise.resolve({ status, json: () => Promise.resolve(body) });
const win = { __FRONTIER_DEBUG__: true, document: fakeDoc, innerWidth: 1000, innerHeight: 800,
  location: { pathname: '/', href: 'http://x.test/', origin: 'http://x.test' }, console: { error() {} },
  history: { pushState() {}, replaceState() {} }, CSS: { escape: s => s }, addEventListener() {}, removeEventListener() {},
  crypto: require('crypto').webcrypto, requestAnimationFrame: () => 1, cancelAnimationFrame() {}, setTimeout,
  fetch: (url, opts) => {
    const method = (opts && opts.method) || 'GET';
    if (!/\/screenshot\//.test(url)) return reply(200, { observations: [], count: 0 });
    calls.push(method + ' ' + url.replace('/api/diagnostics/observations/', ''));
    return method === 'DELETE' ? reply(200, { deleted: true }) : answer(url);
  } };
vm.runInNewContext(bundle, { window: win });
const H = win.__FRONTIER_HUD__, out = {};
const settle = () => new Promise(r => setTimeout(r, 5));
const image = data => () => reply(200, { type: 'image/png', data });
const shot = n => ({ n, tier: 1, path: '.diagnostics/screenshots/s-' + n + '.png' });
const taken = () => { const c = calls; calls = []; return c; };
const thumbs = id => Object.assign({}, H.capThumbs[id]);

(async () => {
  const item = { id: 'OBS-001', screenshots: [shot(1), shot(2), { n: 3, tier: 5, path: null, capture_failed: 'x' }] };
  H.capThumbs['OBS-001'] = { 1: 'data:image/png;base64,MINE' };
  answer = image('QUJD');
  H.drawerUi.renderShots(item, false); await settle();
  out.closed = taken();
  H.drawerUi.renderShots(item, true); H.drawerUi.renderShots(item, true); await settle();
  H.drawerUi.renderShots(item, true); await settle();
  out.open = taken(); out.loaded = thumbs('OBS-001');

  const lost = { id: 'OBS-002', screenshots: [shot(1)] };
  answer = () => reply(404, { error: 'not_found' });
  for (let i = 0; i < 2; i++) { H.drawerUi.renderShots(lost, true); await settle(); }
  out.missing = taken(); out.missingThumbs = thumbs('OBS-002');

  const down = { id: 'OBS-003', screenshots: [shot(1)] };
  answer = () => Promise.reject(new Error('Failed to fetch'));
  H.drawerUi.renderShots(down, true); await settle();
  answer = image('QUJD');
  H.drawerUi.renderShots(down, true); await settle();
  out.retried = taken().length; out.retriedThumbs = thumbs('OBS-003');

  await H.deleteShot('OBS-003', 1); await settle(); taken();
  out.afterDelete = thumbs('OBS-003');
  answer = image('TkVX'); /* the store gave the freed number to a new shot */
  H.drawerUi.renderShots(down, true); await settle();
  out.reused = thumbs('OBS-003');

  let release;
  const late = { id: 'OBS-004', screenshots: [shot(1)] };
  answer = () => new Promise(r => { release = r; }).then(image('T0xE'));
  H.drawerUi.renderShots(late, true); await settle();
  await H.deleteShot('OBS-004', 1); release(); await settle();
  out.lateAfterDelete = thumbs('OBS-004');

  answer = () => reply(200, { type: 'text/html" onerror="x', data: 'QUJD' });
  H.drawerUi.renderShots({ id: 'OBS-005', screenshots: [shot(1)] }, true); await settle();
  out.badType = thumbs('OBS-005');
  console.log(JSON.stringify(out));
  process.exit(0);
})();
