/* Node VM test driver for Session 6 HUD backlog (OBS-151, OBS-153, OBS-154). */
const vm = require('vm'), fs = require('fs');
const bundle = fs.readFileSync(process.argv[2], 'utf8');

function makeEl(tag, attrs) {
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

const panelNodes = {
  card: makeEl('div', { 'data-a': 'card' }), title: makeEl('strong', { 'data-a': 'title' }),
  kind: makeEl('select', { 'data-a': 'kind', value: 'note' }), msg: makeEl('textarea', { 'data-a': 'msg', value: '' }),
  status: makeEl('span', { 'data-a': 'status' }), chips: makeEl('div', { 'data-a': 'chips' }),
  rec: makeEl('button', { 'data-a': 'rec' }), pick: makeEl('button', { 'data-a': 'pick' }),
  log: makeEl('button', { 'data-a': 'log' }), 'cancel-edit': makeEl('button', { 'data-a': 'cancel-edit' }),
  count: makeEl('span', { 'data-a': 'count' }), qcount: makeEl('span', { 'data-a': 'qcount' }),
  'msg-count': makeEl('div', { 'data-a': 'msg-count' }),
};
const drawerNodes = {
  dstatus: makeEl('div', { 'data-a': 'dstatus', 'data-da': 'dstatus' }),
  list: makeEl('div', { 'data-a': 'list' }),
  filter: makeEl('select', { 'data-da': 'filter', value: 'resolved' }),
  page: makeEl('select', { 'data-da': 'page', value: 'all' }),
  sort: makeEl('button', { 'data-da': 'sort' }),
  search: makeEl('input', { 'data-da': 'search', value: '' }),
};

const fakeDoc = {
  documentElement: makeEl('html'), body: makeEl('body'),
  createElement(tag) {
    const el = makeEl(tag);
    el._q = sel => {
      const mA = sel.match(/^\[data-a=([a-z-]+)\]$/);
      if (mA) return (el.className === 'fh-drawer' ? drawerNodes[mA[1]] : panelNodes[mA[1]]) || null;
      const mD = sel.match(/^\[data-da=([a-z-]+)\]$/);
      if (mD) return drawerNodes[mD[1]] || null;
      return null;
    };
    return el;
  },
  querySelector() { return null; }, querySelectorAll() { return []; },
  addEventListener() {}, removeEventListener() {}, defaultView: null,
};

const longPage = '#videos?tab=archive&camera=front_driveway&from=2026-12-01T00:00:00Z&to=2026-12-07T23:59:59Z&sort=desc&filter=high_conf';
const store = [
  { id: 'OBS-001', kind: 'note', status: 'resolved', page_path: '/' + longPage, message: 'long url obs', elements: [], related_ids: [], traces: [] },
  { id: 'OBS-002', kind: 'idea', status: 'resolved', page_path: '/#live', message: 'short url obs', elements: [], related_ids: [], traces: [] },
];
const calls = [];
class FakeHeaders { constructor(i) { this.m = Object.assign({}, i || {}); } set(k, v) { this.m[k] = v; } }
function fakeFetch(url, opts) {
  const method = (opts && opts.method) || 'GET';
  const body = opts && opts.body ? JSON.parse(opts.body) : null;
  calls.push({ url: String(url), method, body });
  if (method === 'GET' && url.includes('/observations?')) {
    return Promise.resolve({ status: 200, json: () => Promise.resolve({ count: store.length, observations: store.slice() }) });
  }
  if (method === 'POST' && url.endsWith('/observation')) {
    return Promise.resolve({ status: 201, json: () => Promise.resolve({ id: 'OBS-003', traces: body.traces || [] }) });
  }
  if (method === 'PATCH' && url.includes('/observations/')) {
    const id = url.split('/').pop();
    const item = store.find(x => x.id === id);
    if (item && body && body.add_trace) {
      item.traces = (item.traces || []).concat([{ recording_id: body.add_trace.recording_id, count: (body.add_trace.timeline || []).length }]);
    }
    return Promise.resolve({ status: 200, json: () => Promise.resolve({ id, traces: item ? item.traces : (body && body.add_trace ? [body.add_trace] : []) }) });
  }
  return Promise.resolve({ status: 200, json: () => Promise.resolve({}) });
}

const win = {
  __FRONTIER_DEBUG__: true, document: fakeDoc, fetch: fakeFetch, Headers: FakeHeaders, URL,
  location: { href: 'http://127.0.0.1:8000/#live', origin: 'http://127.0.0.1:8000', pathname: '/', hash: '#live' },
  console: { error() {} }, history: { pushState() {}, replaceState() {} },
  addEventListener() {}, removeEventListener() {}, innerWidth: 1280, innerHeight: 720,
};
fakeDoc.defaultView = win;
vm.runInNewContext(bundle, { window: win, document: fakeDoc, Date, Math, Array, Object, String, Number, RegExp, Promise, JSON, URL, Uint8Array, encodeURIComponent, parseInt });

const H = win.__FRONTIER_HUD__;
const flush = () => new Promise(r => setImmediate(r));

(async () => {
  const out = {};
  // OBS-153: page filter width containment & option truncation
  out.pageSelectHasClass = /<select[^>]*class="fh-select fh-page-select"[^>]*data-da="page"/.test(H.drawerEl.innerHTML);
  out.pageSelectNoWidthAuto = !/<select[^>]*data-da="page"[^>]*width:\s*auto/.test(H.drawerEl.innerHTML);
  out.cssHasPageClamp = /\.fh-page-select\{[^}]*max-width:\s*130px[^}]*min-width:\s*0/.test(H.panelEl.innerHTML);
  H.drawerState.filter = 'resolved';
  H.toggleDrawer(true);
  await flush();
  const pageHtml = drawerNodes.page.innerHTML;
  const optMatch = pageHtml.match(/<option value="([^"]+)" title="([^"]+)"[^>]*>([^<]+)<\/option>/g) || [];
  const longOpt = optMatch.find(o => o.includes('#videos?'));
  const labelMatch = longOpt && longOpt.match(/>([^<]+)<\/option>/);
  const valMatch = longOpt && longOpt.match(/value="([^"]+)"/);
  const decodedLabel = labelMatch ? labelMatch[1].replace(/&amp;/g, '&') : '';
  out.longPageLen = longPage.length;
  out.longOptValueExact = !!(valMatch && valMatch[1].replace(/&amp;/g, '&') === longPage);
  out.longOptLabelLen = decodedLabel ? decodedLabel.length : 999;
  out.longOptEllipsis = !!(decodedLabel && decodedLabel.endsWith('\u2026'));
  // Selecting full page value filters list and updates select title
  H.drawerEl.listeners.change[0]({ target: { getAttribute: k => (k === 'data-da' ? 'page' : null), value: longPage } });
  out.filteredByLongPageCount = H.drawerUi.visibleItems(H.drawerState).length;
  out.pageSelectTitle = drawerNodes.page.title;

  // OBS-151: collapsed card Link New beside Copy
  H.drawerState.page = 'all';
  H.drawerState.selectedId = null;
  H.drawerUi.renderList(H.drawerEl, H.drawerState);
  const listHtml = drawerNodes.list.innerHTML;
  out.collapsedHasCopyAndLinkNew = /data-da="copy-id" data-id="OBS-001"[^>]*>Copy<\/button>\s*<button[^>]*data-da="link-new" data-id="OBS-001"[^>]*>Link New<\/button>/.test(listHtml);
  const headEl = makeEl('div', { 'data-da': 'select', 'data-id': 'OBS-001' });
  const linkBtn = makeEl('button', { 'data-da': 'link-new', 'data-id': 'OBS-001' });
  headEl.appendChild(linkBtn);
  H.drawerEl.listeners.click[0]({ target: linkBtn });
  out.linkNewOpenedComposer = H.panelOpen;
  out.linkNewPendingRelated = H.pendingRelated.slice();
  out.linkNewMsgPrefill = panelNodes.msg.value;
  out.linkNewKeptCollapsed = H.drawerState.selectedId === null;

  // OBS-154: consecutive Record -> Stop accumulates in H.pendingTraces[]
  H.cancelEdit();
  const r1 = H.record(); H.log('click', '#btn-a'); H.stop();
  const r2 = H.record(); H.log('click', '#btn-b'); H.stop();
  out.pendingCountAfterTwo = H.pendingTraces.length;
  out.pendingIds = H.pendingTraces.map(t => t.id);
  out.pendingTargets = H.pendingTraces.map(t => t.timeline[0] && t.timeline[0].target);
  out.composerPendingChipCount = (panelNodes.chips.innerHTML.match(/data-a="pending-trace-chip"/g) || []).length;

  const postFrom = calls.length;
  await H.logObservation('note', 'two traces post');
  const postCall = calls.filter(c => c.method === 'POST').pop();
  out.postThenPatchIds = calls.slice(postFrom).filter(c => c.method === 'PATCH').map(c => c.body.add_trace.recording_id);
  out.postTracesIds = postCall && postCall.body && Array.isArray(postCall.body.traces) ? postCall.body.traces.map(t => t.recording_id) : [];
  out.postLegacyRid = postCall && postCall.body && postCall.body.recording_id;
  out.pendingClearedAfterPost = H.pendingTraces.length === 0 && H.finished === null;

  // OBS-154: attach-trace from drawer sends sequential PATCH add_trace for all pending traces
  const r3 = H.record(); H.log('click', '#btn-c'); H.stop();
  const r4 = H.record(); H.log('click', '#btn-d'); H.stop();
  const patchBefore = calls.length;
  const attachBtn = makeEl('button', { 'data-da': 'attach-trace', 'data-id': 'OBS-001' });
  H.drawerEl.listeners.click[0]({ target: attachBtn });
  await flush(); await flush();
  const attachPatches = calls.slice(patchBefore).filter(c => c.method === 'PATCH');
  out.drawerAttachIds = attachPatches.map(c => c.body && c.body.add_trace && c.body.add_trace.recording_id);
  out.pendingClearedAfterDrawerAttach = H.pendingTraces.length === 0 && H.finished === null;

  // OBS-154: edit save sends all pending traces via PATCH add_trace
  H.openInComposer(store[0]);
  const r5 = H.record(); H.log('click', '#btn-e'); H.stop();
  const r6 = H.record(); H.log('click', '#btn-f'); H.stop();
  const editBefore = calls.length;
  await H.logObservation('note', 'updated with two traces');
  const editPatches = calls.slice(editBefore).filter(c => c.method === 'PATCH');
  out.editAddTraceIds = editPatches.map(c => c.body && c.body.add_trace && c.body.add_trace.recording_id);
  out.pendingClearedAfterEdit = H.pendingTraces.length === 0 && H.finished === null;
  out.expectedIds = { r1, r2, r3, r4, r5, r6 };

  process.stdout.write(JSON.stringify(out));
})().catch(err => { process.stderr.write(String(err.stack || err)); process.exit(1); });
