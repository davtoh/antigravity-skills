/* Node VM driver for OBS-006: Capture without a picked element must say "pick an element first" and never act silently. */
const vm = require('vm'), fs = require('fs');
const bundle = fs.readFileSync(process.argv[2], 'utf8');
function makeEl(tag) {
  return { tagName: tag.toUpperCase(), attrs: {}, children: [], style: {}, nodeType: 1, value: '', parentNode: null, hidden: false,
    textContent: '', innerHTML: '', className: '', listeners: {}, getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; },
    setAttribute(k, v) { this.attrs[k] = String(v); }, addEventListener() {}, removeEventListener() {},
    appendChild(c) { this.children.push(c); c.parentNode = this; return c; }, removeChild(c) { return c; }, getRootNode() { return fakeDoc; },
    getBoundingClientRect: () => ({ left: 0, top: 0, width: 10, height: 10 }), closest() { return null; },
    querySelector() { return null; }, querySelectorAll() { return []; } };
}
const fakeDoc = { documentElement: makeEl('html'), body: makeEl('body'), defaultView: null, createElement: makeEl,
  querySelector() { return null; }, querySelectorAll() { return []; }, addEventListener() {}, removeEventListener() {} };
let fetchCalls = 0;
const win = { __FRONTIER_DEBUG__: true, document: fakeDoc, innerWidth: 1000, innerHeight: 800,
  location: { pathname: '/', href: 'http://x.test/', origin: 'http://x.test' }, console: { error() {} },
  history: { pushState() {}, replaceState() {} }, CSS: { escape: s => s }, addEventListener() {}, removeEventListener() {},
  crypto: require('crypto').webcrypto, requestAnimationFrame: () => 1, cancelAnimationFrame() {},
  fetch: () => { fetchCalls++; return Promise.resolve({ status: 404, json: () => Promise.resolve({}) }); } };
vm.runInNewContext(bundle, { window: win });
const H = win.__FRONTIER_HUD__, out = {};

const said = [];
H.captureAction({ id: 'OBS-001', page_path: '/p' }, false, t => said.push(t));
out.noPickSays = said;
out.noPickFetches = fetchCalls;
const gone = [];
H.captureAction(null, false, t => gone.push(t));
out.unresolvedSays = gone;
const full = [];
H.captureAction({ id: 'OBS-001' }, true, t => full.push(t));
out.fullStarts = full[0];
Promise.all([
  H.captureObservation({ id: 'OBS-001' }, false),
  H.captureObservation({ id: 'OBS-001', selector: '#nope', page_path: '/p' }, false),
]).then(([noPick, missing]) => {
  out.noPickResult = noPick; out.missingResult = missing;
  console.log(JSON.stringify(out));
  process.exit(0);
});
