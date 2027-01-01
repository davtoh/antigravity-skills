/* Node VM driver for OBS-008 / OBS-003 / D5 / D6: the Attach menu in the expanded card, the flat dialog row, shot advice, pending shots uploaded after Log, one Link New per card. */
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
const calls = [], bodies = [];
let nextN = 1;
function reply(status, body) { return Promise.resolve({ status, json: () => Promise.resolve(body) }); }
const win = { __FRONTIER_DEBUG__: true, document: fakeDoc, innerWidth: 1000, innerHeight: 800,
  location: { pathname: '/', href: 'http://x.test/', origin: 'http://x.test' }, console: { error() {} },
  history: { pushState() {}, replaceState() {} }, CSS: { escape: s => s }, addEventListener() {}, removeEventListener() {},
  crypto: require('crypto').webcrypto, requestAnimationFrame: () => 1, cancelAnimationFrame() {}, setTimeout,
  localStorage: { getItem() { return null; }, setItem() {}, removeItem() {} },
  fetch: (url, opts) => {
    const method = (opts && opts.method) || 'GET';
    calls.push(method + ' ' + url); if (opts && opts.body) bodies.push(JSON.parse(opts.body));
    if (method === 'POST' && /\/screenshot$/.test(url)) return reply(201, { n: nextN++, tier: 1 });
    if (method === 'POST' && /\/observation$/.test(url)) return reply(201, { id: 'OBS-009' });
    return reply(200, { observations: [], count: 0 });
  } };
vm.runInNewContext(bundle, { window: win });
const H = win.__FRONTIER_HUD__, out = {};
H.capture = () => Promise.resolve({ png: 'data:image/png;base64,SHOT', tier: 1, size: { w: 1, h: 1 }, dpr: 1, failures: [], tag: 'html', rect: { x: 0, y: 0, w: 1, h: 1 } });
const nodes = { status: makeEl('span'), chips: makeEl('div'), msg: makeEl('textarea'), pending: makeEl('div'), advice: makeEl('div'), toggle: makeEl('button') };
H.panelEl.querySelector = sel => (sel.indexOf('status') >= 0 ? nodes.status : sel.indexOf('pending-shots') >= 0 ? nodes.pending : sel.indexOf('shot-advice') >= 0 ? nodes.advice :
  sel.indexOf('chips') >= 0 ? nodes.chips : sel === '[data-a=msg]' ? nodes.msg : sel === '[data-a=toggle]' ? nodes.toggle : null);
const count = (h, s) => h.split(s).length - 1;
const shotPosts = () => calls.filter(c => /^POST .*\/screenshot$/.test(c));
function clickPanel(attrs) {
  const btn = { tagName: 'BUTTON', attrs, getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }, closest(s) { return s.indexOf('details') >= 0 ? null : this; } };
  H.panelEl.listeners.click.forEach(fn => fn({ target: btn }));
}

const item = { id: 'OBS-001', kind: 'note', message: 'm', status: 'open', page_path: '/', related: ['OBS-002'] };
const openHtml = H.drawerUi.renderCard(item, { selectedId: 'OBS-001', drafts: {}, items: [item] });
const closedHtml = H.drawerUi.renderCard(item, { selectedId: null, drafts: {}, items: [item] });
const menu = (openHtml.match(/<details class="fh-menu" data-attach-menu="da">[\s\S]*?<\/details>/) || [''])[0];
out.card = { menus: count(openHtml, 'data-attach-menu="da"'), linkNew: count(openHtml, 'data-da="link-new"'), closedMenus: count(closedHtml, 'data-attach-menu'),
  inMenu: ['attach-pick', 'capture', 'capture-full', 'attach-file', 'attach-trace'].filter(a => menu.indexOf('data-da="' + a + '" data-id="OBS-001"') >= 0),
  loose: count(openHtml.replace(menu, ''), 'data-da="capture'), looseTrace: count(openHtml.replace(menu, ''), 'data-da="attach-trace"'), pickLabel: /Pick element/.test(menu) };
out.dialogMarkup = H.panelMarkup();
// D5 in the drawer card: advice with Link New from 4 shots on an open card, none below 4 or on a closed observation.
const shots = k => [1, 2, 3, 4, 5].slice(0, k).map(n => ({ n, tier: 1, path: 'p' }));
const cardWith = (k, status) => H.drawerUi.renderCard(Object.assign({}, item, { screenshots: shots(k), status: status || 'open' }), { selectedId: 'OBS-001', drafts: {}, items: [item] });
const adviceIn = h => (h.match(/data-da="shot-advice">[^<]*<button[^>]*data-da="link-new" data-id="OBS-001"/) || [''])[0] ? (h.match(/shot-advice">([^<]*)/) || [])[1].trim() : '';
out.cardAdvice = { three: adviceIn(cardWith(3)), four: adviceIn(cardWith(4)), dismissed: adviceIn(cardWith(5, 'dismissed')) };
// D5 warning: arms once per key and mode, a second identical call goes ahead.
out.warn = { first: H.captureWarning('k', true, 5, 1), again: H.captureWarning('k', true, 5, 1), underCap: H.captureWarning('k', true, 4, 1),
  pickedOver: H.captureWarning('k', false, 4, 2), modeSwap: H.captureWarning('k', true, 5, 1) };
// Review fix: a Shot picked click between two Full page clicks on a big page must not leave the two warnings out of step.
const realQsa = fakeDoc.querySelectorAll; fakeDoc.querySelectorAll = () => ({ length: 1e6 });
out.mixed = [H.captureWarning('m', true, 5, 1), H.captureWarning('m', false, 5, 1), H.captureWarning('m', true, 5, 1), H.captureWarning('m', true, 5, 1)].map(w => w.replace(/Large page[^]*/, 'BIG').replace(/Only 5[^.]*\. Choose again[^.]*/, 'CAP'));
fakeDoc.querySelectorAll = realQsa;
// Review fix: shots still uploading count toward the card's cap.
H.upShots['OBS-077'] = [{ shot: {}, state: 'uploading' }, { shot: {}, state: 'error' }];
let cardSay = ''; H.captureAction({ id: 'OBS-077', screenshots: shots(4) }, true, t => { cardSay = cardSay || t; });
out.uploading = { n: H.uploadingShots('OBS-077'), says: cardSay };
H.upShots['OBS-077'] = [];
H.panelOpen = true; H.syncToggle(H.panelEl); out.toggle = [nodes.toggle.textContent, nodes.toggle.title];
H.panelOpen = false; H.syncToggle(H.panelEl); out.toggle.push(nodes.toggle.textContent);

H.editingId = null; H.clearPicks();
H.dialogCapture(false).then(noPick => {
  out.noPick = { says: noPick, posts: shotPosts().length, pending: H.pendingShots.length };
  return H.dialogCapture(true);
}).then(text => {
  out.queued = { says: text, posts: shotPosts().length, pending: H.pendingShots.length };
  H.updateUi();
  out.queuedChips = { chips: count(nodes.pending.innerHTML, 'data-a="pending-shot"'), drop: count(nodes.pending.innerHTML, 'data-a="att-drop"'), inCoreChips: count(nodes.chips.innerHTML, 'pending-shot') };
  return H.dialogCapture(true);
}).then(() => {
  clickPanel({ 'data-a': 'att-drop', 'data-idx': '1' });
  out.afterDrop = H.pendingShots.length;
  return H.logObservation('note', 'new one');
}).then(res => {
  out.logged = { id: res.id, posts: shotPosts(), pending: H.pendingShots.length, says: nodes.status.textContent };
  calls.length = 0;
  H.openInComposer({ id: 'OBS-001', kind: 'note', message: 'edit me' });
  return H.dialogCapture(true);
}).then(text => {
  out.edit = { says: text, posts: shotPosts(), pending: H.pendingShots.length };
  H.cancelEdit();
  return H.dialogCapture(true);
}).then(() => {
  H.openInComposer({ id: 'OBS-002', kind: 'note', message: 'other' });
  out.parkOnOpen = { pending: H.pendingShots.length, says: nodes.status.textContent, chips: count(nodes.pending.innerHTML, 'pending-shot') };
  // Race: Open (or Log) while a capture is still running must discard the late shots, not queue them for another observation.
  H.cancelEdit(); out.parkOnOpen.restored = H.pendingShots.length;
  H.pendingShots = []; calls.length = 0;
  const real = H.capture; let release;
  H.capture = () => new Promise(r => { release = () => r({ png: 'data:image/png;base64,LATE', tier: 1, size: { w: 1, h: 1 }, dpr: 1, failures: [], tag: 'html', rect: {} }); });
  const late = H.dialogCapture(true);
  return Promise.resolve().then(() => { H.openInComposer({ id: 'OBS-003', kind: 'note', message: 'x' }); release(); H.capture = real; return late; });
}).then(text => {
  out.race = { says: text, pending: H.pendingShots.length, posts: shotPosts().length };
  H.cancelEdit();
  return H.dialogCapture(true);
}).then(() => { bodies.length = 0; calls.length = 0; return H.logObservation('note', '  '); }).then(res => {
  out.shotsOnly = { http: res.http, message: (bodies[0] || {}).message, posts: shotPosts().length, pending: H.pendingShots.length };
  // D5 in the dialog: 4 queued shots show advice with a one-click Log and start linked; a 6th waits for a second click.
  H.pendingShots = shots(4).map(() => ({ png: 'data:image/png;base64,Q', tier: 1 })); H.renderPendingShots();
  out.dialogAdvice = { hidden: nodes.advice.hidden, link: count(nodes.advice.innerHTML, 'data-a="shot-link"'), label: /Log and start linked/.test(nodes.advice.innerHTML) };
  H.pendingShots.push({ png: 'data:image/png;base64,Q', tier: 1 });
  return H.dialogCapture(true);
}).then(text => {
  out.sixth = { first: text, pending: H.pendingShots.length };
  return H.dialogCapture(true);
}).then(() => {
  out.sixth.after = H.pendingShots.length;
  nodes.msg.value = 'base'; calls.length = 0;
  clickPanel({ 'data-a': 'shot-link' });
  return new Promise(r => setTimeout(r, 50));
}).then(() => {
  out.logAndLink = { related: H.pendingRelated.slice(), msg: nodes.msg.value, open: H.panelOpen, posted: calls.filter(c => /^POST .*\/observation$/.test(c)).length };
  // Review fix: when Save brings a parked card back, do not link that card; say how to start the follow-up instead.
  const realParked = H.parkedCount; H.parkedCount = () => 1; H.pendingRelated = []; nodes.msg.value = 'second';
  return H.logAndLink().then(() => { H.parkedCount = realParked; out.parkedLink = { related: H.pendingRelated.slice(), says: nodes.status.textContent }; });
}).then(() => {
  console.log(JSON.stringify(out));
  process.exit(0);
}).catch(e => { console.error(e && e.stack || e); process.exit(1); });
