/* Node VM test driver for OBS-051..054: pill anchoring, Record/Stop toggle, Pick toggle-off, tooltips. */
const vm = require('vm'), fs = require('fs');
const bundle = fs.readFileSync(process.argv[2], 'utf8');

function makeEl(tag, attrs) {
  return {
    tagName: tag.toUpperCase(), attrs: Object.assign({}, attrs || {}), children: [], style: {}, nodeType: 1,
    value: '', parentNode: null, hidden: false, textContent: '', innerHTML: '', className: '', listeners: {},
    getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; },
    setAttribute(k, v) { this.attrs[k] = String(v); },
    addEventListener(n, f) { (this.listeners[n] = this.listeners[n] || []).push(f); },
    removeEventListener() {},
    appendChild(c) { this.children.push(c); c.parentNode = this; return c; },
    removeChild(c) { this.children = this.children.filter(x => x !== c); return c; },
    getRootNode() { return fakeDoc; },
    getBoundingClientRect: () => ({ x: 0, y: 0, left: 0, top: 0, width: 3, height: 4 }),
    closest(sel) {
      const m = sel.match(/^\[([a-z-]+)(?:="([^"]*)")?\]$/);
      let cur = this;
      while (cur) {
        if (m && cur.getAttribute && (m[2] !== undefined ? cur.getAttribute(m[1]) === m[2] : cur.getAttribute(m[1]) !== null)) return cur;
        cur = cur.parentNode;
      }
      return null;
    },
    querySelector(sel) { return this._q ? this._q(sel) : null; }, querySelectorAll() { return []; },
  };
}

const nodes = {};
['card', 'status', 'chips', 'msg', 'kind', 'rec', 'pick', 'toggle', 'title', 'log', 'cancel-edit'].forEach(k => { nodes[k] = makeEl('button', { 'data-a': k }); });
// Pill sits at the card's bottom when open (y=300) and at the panel top when closed (y=120): the "snap" bug.
nodes.card.hidden = true; // mirrors the real card, which starts collapsed
const state = { panel: null };
nodes.toggle.getBoundingClientRect = () => {
  const open = !nodes.card.hidden, top = parseFloat(state.panel.style.top || '0') + (open ? 180 : 0);
  return { left: parseFloat(state.panel.style.left || '0') + 100, top, width: 90, height: 30 };
};
const fakeDoc = {
  documentElement: makeEl('html'), body: makeEl('body'), defaultView: null,
  createElement(tag) {
    const el = makeEl(tag);
    el._q = sel => { const m = sel.match(/^\[data-a=([a-z-]+)\]$/); return m ? nodes[m[1]] || null : null; };
    el.getBoundingClientRect = () => ({ left: parseFloat(el.style.left || '0'), top: parseFloat(el.style.top || '0'), width: 200, height: nodes.card.hidden ? 30 : 210 });
    if (!state.panel) state.panel = el;
    return el;
  },
  querySelector() { return null; }, querySelectorAll() { return []; }, addEventListener() {}, removeEventListener() {},
};
const win = {
  __FRONTIER_DEBUG__: true, document: fakeDoc, innerWidth: 1000, innerHeight: 800,
  location: { pathname: '/', href: 'http://x.test/', origin: 'http://x.test' }, console: { error() {} },
  history: { pushState() {}, replaceState() {} }, CSS: { escape: s => s }, addEventListener() {}, removeEventListener() {},
  crypto: require('crypto').webcrypto, requestAnimationFrame: () => 1, cancelAnimationFrame() {},
  fetch: () => Promise.resolve({ status: 404, json: () => Promise.resolve({}) }),
};
vm.runInNewContext(bundle, { window: win });
const H = win.__FRONTIER_HUD__, p = state.panel;
const click = a => (p.listeners.click || []).forEach(fn => fn({ target: nodes[a] }));
const out = { noStopButton: !p.innerHTML.includes('data-a="stop"') };

// OBS-051: dragged panel -> closing keeps the pill where it was.
p.style.left = '400px'; p.style.top = '100px';
click('toggle'); // open: pill moves to y=280 in flow, anchor shifts panel up
const openPill = nodes.toggle.getBoundingClientRect();
click('toggle'); // close
const closedPill = nodes.toggle.getBoundingClientRect();
out.pillStableAcrossToggle = openPill.top === closedPill.top && openPill.left === closedPill.left;
out.pillTopAfterClose = closedPill.top;
out.cardClosedAgain = nodes.card.hidden;

// OBS-052: one button toggles record <-> stop.
let rec = false; const log = [];
H.isRecording = () => rec; H.record = () => { rec = true; log.push('record'); }; H.stop = () => { rec = false; log.push('stop'); };
click('rec'); click('rec');
out.recLog = log;
rec = true; H.timeline = [1, 2]; H.updateUi();
out.recLabelWhileRecording = nodes.rec.textContent;
rec = false; H.updateUi();
out.recLabelIdle = nodes.rec.textContent;

// OBS-053: second Pick click cancels.
let picking = false; const plog = [];
H.isPicking = () => picking; H.pick = () => { picking = true; plog.push('pick'); }; H.exitPick = () => { picking = false; plog.push('exit'); };
click('pick'); click('pick');
out.pickLog = plog;

// OBS-054: tooltips.
const html = p.innerHTML;
out.tooltips = ['data-a="pick" title=', 'data-a="rec" title=', 'option value="note" title=', 'option value="element" title=',
  'option value="idea" title=', 'option value="error" title=', 'option value="network" title='].every(s => html.includes(s));
console.log(JSON.stringify(out));
