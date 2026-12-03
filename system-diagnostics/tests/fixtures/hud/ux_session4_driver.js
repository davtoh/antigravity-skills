/* Node VM driver for Session 4 HUD usability (OBS-101..103, 109, 111, 112, 131, 132). */
const vm = require('vm'), fs = require('fs');
const bundle = fs.readFileSync(process.argv[2], 'utf8');

function makeEl(tag, attrs) {
  return {
    tagName: tag.toUpperCase(), attrs: Object.assign({}, attrs || {}), children: [], style: {},
    nodeType: 1, value: (attrs && attrs.value) || '', parentNode: null, hidden: false,
    textContent: '', innerHTML: '', className: '', listeners: {}, focused: 0, scrolled: 0,
    getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; },
    setAttribute(k, v) { this.attrs[k] = String(v); },
    addEventListener(n, f) { (this.listeners[n] = this.listeners[n] || []).push(f); },
    removeEventListener() {},
    appendChild(c) { this.children.push(c); c.parentNode = this; return c; },
    removeChild(c) { this.children = this.children.filter(x => x !== c); c.parentNode = null; return c; },
    focus() { this.focused++; }, scrollIntoView() { this.scrolled++; }, select() {},
    getRootNode() { return fakeDoc; },
    getBoundingClientRect: () => ({ x: 1, y: 2, width: 3, height: 4 }),
    closest(sel) {
      let cur = this;
      const m = sel.match(/^\[([a-z-]+)(?:="([^"]*)")?\]$/);
      while (cur && m) {
        if (cur.getAttribute && (m[2] !== undefined ? cur.getAttribute(m[1]) === m[2] : cur.getAttribute(m[1]) !== null)) return cur;
        cur = cur.parentNode;
      }
      return null;
    },
    querySelector(sel) { return this._q ? this._q(sel) : null; },
    querySelectorAll(sel) { return this._qa ? this._qa(sel) : []; },
  };
}

const panelNodes = {
  card: makeEl('div', { 'data-a': 'card' }), msg: makeEl('textarea', { 'data-a': 'msg', value: '' }),
  'msg-count': makeEl('div', { 'data-a': 'msg-count' }), status: makeEl('span', { 'data-a': 'status' }),
  chips: makeEl('div', { 'data-a': 'chips' }), kind: makeEl('select', { 'data-a': 'kind', value: 'note' }),
};
panelNodes.card.hidden = true;
const drawerNodes = {
  dstatus: makeEl('div', { 'data-a': 'dstatus' }), list: makeEl('div', { 'data-a': 'list' }),
  page: makeEl('select', { 'data-da': 'page', value: 'all' }), sort: makeEl('button', { 'data-da': 'sort' }),
};
const cardEls = {};
const relIn = makeEl('input', { 'data-da': 'rel-input', value: '' });
const relPreview = makeEl('div', { 'data-da': 'rel-preview' });
const cardOpen = makeEl('div', { 'data-obs-id': 'OBS-001' });
cardOpen.appendChild(relIn);
const msgEl = makeEl('textarea', { 'data-da': 'msg', value: 'live one' }), kindEl = makeEl('select', { 'data-da': 'kind', value: 'idea' });
const countEl = makeEl('div', { 'data-da': 'msg-count' }), saveEl = makeEl('button', { 'data-da': 'save' });
const cardNodes = { 'rel-input': relIn, 'rel-preview': relPreview, msg: msgEl, kind: kindEl, 'msg-count': countEl, save: saveEl };
cardOpen._q = sel => { const m = sel.match(/\[data-da=([a-z-]+)\]/); return (m && cardNodes[m[1]]) || null; };
[relIn, msgEl, kindEl, countEl, saveEl].forEach(n => { n.parentNode = cardOpen; });
cardEls['OBS-001'] = cardOpen;

const fakeDoc = {
  documentElement: makeEl('html'), body: makeEl('body'),
  createElement(tag) {
    const el = makeEl(tag);
    el._q = sel => {
      const mA = sel.match(/^\[data-a=([a-z-]+)\]$/);
      if (mA) return (el.className === 'fh-drawer' ? drawerNodes[mA[1]] : panelNodes[mA[1]]) || null;
      const mD = sel.match(/^\[data-da=([a-z-]+)\]$/);
      if (mD) return drawerNodes[mD[1]] || null;
      const mO = sel.match(/^\[data-obs-id="([^"]+)"\]/);
      if (mO && / \[data-da=rel-input\]$/.test(sel)) return relIn;
      return mO ? (cardEls[mO[1]] || null) : null;
    };
    el._qa = sel => (sel === '[data-obs-id]' ? Object.values(cardEls) : []);
    return el;
  },
  querySelector() { return null; }, querySelectorAll() { return []; },
  addEventListener() {}, removeEventListener() {}, defaultView: null,
};

const store = [
  { id: 'OBS-001', kind: 'idea', status: 'open', page_path: '/#live', message: 'live one', elements: [], related_ids: [],
    resolution: 'fixed in sprint 3', linked_commit: 'abc1234', traces: [{ recording_id: 'rec-a', count: 4 }, { recording_id: 'rec-b', count: 6 }] },
  { id: 'OBS-002', kind: 'note', status: 'open', page_path: '/#videos', message: 'videos one', elements: [], related_ids: [] },
  { id: 'OBS-003', kind: 'note', status: 'open', page_path: '/#live', message: 'live two', elements: [], related_ids: [] },
  { id: 'OBS-000', kind: 'note', status: 'confirmed', page_path: '/#studio', message: 'closed old one', elements: [], related_ids: [] },
];
const calls = [];
let failNext = false, nextPatch = null, delayId = null;
function fakeFetch(url, opts) {
  const method = (opts && opts.method) || 'GET', body = opts && opts.body ? JSON.parse(opts.body) : null;
  calls.push({ url: String(url), method, body });
  const reply = (st, j) => Promise.resolve({ status: st, json: () => Promise.resolve(j) });
  if (method === 'GET' && url.includes('/observations?')) return reply(200, { count: 3, observations: store.slice(0, 3) });
  if (method === 'PATCH' && failNext) { failNext = false; return reply(500, { message: 'boom' }); }
  if (method === 'PATCH' && nextPatch) { const j = nextPatch; nextPatch = null; return reply(200, j); }
  const m = String(url).match(/\/observations\/(OBS-\d+)$/);
  if (m && method === 'GET') {
    const it = store.find(o => o.id === m[1]);
    if (it && delayId === m[1]) return new Promise(r => setTimeout(() => r({ status: 200, json: () => Promise.resolve(it) }), 10));
    return it ? reply(200, it) : reply(404, {});
  }
  if (method === 'POST') return reply(201, { id: 'OBS-009' });
  return reply(200, {});
}
const win = {
  __FRONTIER_DEBUG__: true, document: fakeDoc,
  location: { pathname: '/dash', hash: '#live', href: 'http://x.test/dash', origin: 'http://x.test' },
  console: { error() {} }, history: { pushState() {}, replaceState() {} },
  URL: function (u, b) { return new URL(u, b); }, CSS: { escape: s => s }, addEventListener() {}, removeEventListener() {},
  crypto: require('crypto').webcrypto, requestAnimationFrame: () => 1, cancelAnimationFrame() {}, fetch: fakeFetch,
};
vm.runInNewContext(bundle, { window: win });
const H = win.__FRONTIER_HUD__;
const flush = () => new Promise(r => setTimeout(r, 15));
const clickEl = (c, t) => (c.listeners.click || []).forEach(fn => fn({ target: t }));
const inputEl = (c, t) => (c.listeners.input || []).forEach(fn => fn({ target: t }));

(async () => {
  await flush();
  const out = {};
  // OBS-101: live counter + save guard (no silent truncation)
  panelNodes.msg.value = 'x'.repeat(10);
  inputEl(H.panelEl, panelNodes.msg);
  out.counterShort = panelNodes['msg-count'].textContent;
  panelNodes.msg.value = 'y'.repeat(4001);
  inputEl(H.panelEl, panelNodes.msg);
  out.counterOver = panelNodes['msg-count'].textContent.includes('4001/4000') && panelNodes['msg-count'].attrs['data-over'] === 'true';
  const before = calls.length;
  const guarded = await H.logObservation('note', panelNodes.msg.value);
  out.guardError = guarded.error;
  out.guardNoRequest = calls.length === before;
  const okMsg = 'z'.repeat(4000);
  await H.logObservation('note', okMsg);
  const post = calls.filter(c => c.method === 'POST').pop();
  out.fullMessageSent = post.body.message.length === 4000;

  // OBS-132 / OBS-111: Link New opens composer pre-linked; POST carries related_ids
  panelNodes.msg.value = '';
  clickEl(H.drawerEl || H.panelEl, makeEl('button', { 'data-da': 'link-new', 'data-id': 'OBS-001' }));
  H.toggleDrawer(true);
  await flush();
  clickEl(H.drawerEl, makeEl('button', { 'data-da': 'link-new', 'data-id': 'OBS-001' }));
  out.linkedPending = H.pendingRelated.slice();
  out.linkedPrefill = panelNodes.msg.value;
  out.linkedChip = H.relatedChips().includes('Follow-up to OBS-001');
  out.cardOpened = panelNodes.card.hidden === false;
  await H.logObservation('note', panelNodes.msg.value);
  const post2 = calls.filter(c => c.method === 'POST').pop();
  out.postRelated = post2.body.related_ids;
  out.pendingClearedAfterSave = H.pendingRelated.length === 0;

  // OBS-109: attach appends via add_trace (never overwrites); per-trace remove
  H.openInComposer({ id: 'OBS-001', kind: 'idea', message: 'edit me', traces: store[0].traces });
  H.finished = { id: 'rec-new', window: { a: 1 }, timeline: [{ t: 1 }], count: 1 };
  await H.logObservation('idea', 'edit me');
  const patch = calls.filter(c => c.method === 'PATCH').pop();
  out.patchAddTrace = patch.body.add_trace && patch.body.add_trace.recording_id;
  out.patchNoOverwrite = patch.body.recording_id === undefined && patch.body.timeline === undefined;
  clickEl(H.drawerEl, makeEl('button', { 'data-da': 'remove-trace', 'data-id': 'OBS-001', 'data-rid': 'rec-a' }));
  await flush();
  out.removePatch = calls.filter(c => c.method === 'PATCH').pop().body;

  // OBS-103 / OBS-102: copy ID chip fills rel-input; exact closed ID preview
  H.drawerState.selectedId = 'OBS-001';
  const copied = [];
  win.navigator = { clipboard: { writeText: t => { copied.push(t); return Promise.resolve(); } } };
  clickEl(H.drawerEl, makeEl('button', { 'data-da': 'copy-id', 'data-id': 'OBS-003' }));
  await flush();
  out.copied = copied;
  out.relInputFilled = relIn.value;
  relIn.value = 'OBS-000';
  inputEl(H.drawerEl, relIn);
  await flush();
  out.exactPreview = relPreview.textContent;
  relIn.value = 'OBS-777';
  inputEl(H.drawerEl, relIn);
  await flush();
  out.missingPreview = relPreview.textContent;

  // OBS-112: page filter / group
  H.drawerState.items = store.slice(0, 3);
  out.pageOptions = H.drawerUi.pageOptions(H.drawerState);
  H.drawerState.page = '#live';
  out.liveOnly = H.drawerUi.visibleItems(H.drawerState).map(i => i.id).sort();
  (H.drawerEl.listeners.change || []).forEach(fn => fn({ target: makeEl('select', { 'data-da': 'page', value: '#videos' }) }));
  out.afterChange = [H.drawerState.page, H.drawerUi.visibleItems(H.drawerState).map(i => i.id)];
  drawerNodes.page.attrs['data-da'] = 'page';

  // OBS-131: jump-rel focuses + highlights the target card; OBS-111 prior resolution
  H.drawerState.page = 'all';
  clickEl(H.drawerEl, makeEl('span', { 'data-da': 'jump-rel', 'data-id': 'OBS-001' }));
  out.focus = { focused: cardOpen.focused, scrolled: cardOpen.scrolled, hl: cardOpen.attrs['data-highlight'] };
  const html = H.drawerUi.renderCard(store[0], { selectedId: 'OBS-001', drafts: {}, items: store });
  out.cardHtml = {
    copy: html.includes('data-da="copy-id"'), linkNew: html.includes('data-da="link-new"'),
    prior: html.includes('Previous resolution: fixed in sprint 3') && html.includes('abc1234'),
    removeTraces: (html.match(/data-da="remove-trace"/g) || []).length, preview: html.includes('data-da="rel-preview"'),
  };

  // ---- Milestone 2 hardening regressions (drawer/composer/follow-up guards) ----
  const m2 = out.m2 = {}, chipCount = () => (panelNodes.chips.innerHTML.match(/data-a="remove-trace"/g) || []).length;
  const dstatus = () => drawerNodes.dstatus.textContent;
  H.cancelEdit();
  H.drawerState.items = store.slice(0, 3);
  H.openInComposer({ id: 'OBS-001', kind: 'idea', message: 'edit me', recording_id: 'rec-b', timeline: [{ t: 1 }], traces: [{ recording_id: 'rec-a', count: 4 }, { recording_id: 'rec-b', count: 6 }] });
  m2.chipsBefore = chipCount();
  clickEl(H.panelEl, makeEl('button', { 'data-a': 'remove-trace', 'data-rid': 'rec-a' }));
  m2.chipsAfter = chipCount();
  const n0 = calls.length, blank = await H.logObservation('idea', '   ');
  m2.blank = [blank.error, calls.length === n0];
  await H.logObservation('idea', 'edit me');
  const sent = calls.slice(n0).filter(c => c.method === 'PATCH').map(c => c.body);
  m2.removeSeq = [sent.length, sent[0], 'traces' in sent[sent.length - 1]];
  clickEl(H.drawerEl, makeEl('button', { 'data-da': 'open', 'data-id': 'OBS-001' }));
  m2.openTraces = H.editTraces.map(t => t.recording_id);
  clickEl(H.drawerEl, makeEl('button', { 'data-da': 'link-new', 'data-id': 'OBS-002' }));
  m2.linkBlocked = dstatus();
  H.cancelEdit();
  panelNodes.msg.value = '';
  H.openFollowUp('OBS-001');
  H.panelOpen = false; panelNodes.card.hidden = true;
  H.openFollowUp('OBS-002');
  m2.followReset = [H.pendingRelated.slice(), panelNodes.msg.value];
  H.pendingRelated = []; panelNodes.msg.value = ''; H.panelOpen = false;

  H.drawerState.selectedId = 'OBS-001';
  msgEl.value = 'q'.repeat(4001);
  inputEl(H.drawerEl, msgEl);
  m2.drawerCounter = [countEl.textContent.includes('4001/4000'), countEl.attrs['data-over']];
  const n1 = calls.length, saveBtn = () => makeEl('button', { 'data-da': 'save', 'data-id': 'OBS-001' });
  clickEl(H.drawerEl, saveBtn());
  m2.saveTooLong = [calls.length === n1, dstatus().includes('shorten')];
  msgEl.value = 'fine'; failNext = true;
  clickEl(H.drawerEl, saveBtn()); await flush();
  m2.saveHttpFail = [dstatus(), 'OBS-001' in H.drawerState.drafts];
  delete H.drawerState.drafts['OBS-001'];

  H.finished = { id: 'rec-z', window: {}, timeline: [{ t: 1 }], count: 1 };
  const attach = () => clickEl(H.drawerEl, makeEl('button', { 'data-da': 'attach-trace', 'data-id': 'OBS-001' }));
  failNext = true; attach(); await flush();
  m2.attachFail = [H.finished && H.finished.id, dstatus().includes('Attach trace failed')];
  attach(); await flush();
  m2.attachNoEcho = H.finished && H.finished.id;
  nextPatch = { traces: [{ recording_id: 'rec-z' }] }; attach(); await flush();
  m2.attachOk = H.finished;

  H.drawerState.items = store.slice(0, 3);
  const item1 = H.drawerState.items[0], linkRel = () => clickEl(H.drawerEl, makeEl('button', { 'data-da': 'link-rel', 'data-id': 'OBS-001' }));
  relIn.value = 'OBS-002'; item1.related_ids = ['OBS-002'];
  const n2 = calls.length;
  linkRel(); await flush();
  m2.linkDup = [calls.length === n2, dstatus()];
  item1.related_ids = []; failNext = true; linkRel(); await flush();
  m2.linkHttp = dstatus();
  item1.related_ids = [];

  H.drawerState.query = 'zzz'; H.drawerState.page = '#videos';
  clickEl(H.drawerEl, makeEl('span', { 'data-da': 'jump-rel', 'data-id': 'OBS-001' }));
  m2.jumpLocal = [H.drawerState.query, H.drawerState.page];
  H.drawerState.query = 'zzz'; H.drawerState.page = '#videos';
  clickEl(H.drawerEl, makeEl('span', { 'data-da': 'jump-rel', 'data-id': 'OBS-555' }));
  await flush();
  m2.jumpRemote = [H.drawerState.query, H.drawerState.page, H.drawerState.filter];
  H.drawerState.filter = 'active';

  delayId = 'OBS-000';
  relIn.value = 'OBS-000'; inputEl(H.drawerEl, relIn);
  relIn.value = 'OBS-777'; inputEl(H.drawerEl, relIn);
  await new Promise(r => setTimeout(r, 40));
  m2.previewRace = relPreview.textContent; delayId = null;

  let execed = 0; fakeDoc.execCommand = () => { execed++; return true; };
  win.navigator = { clipboard: { writeText: () => Promise.reject(new Error('denied')) } };
  m2.copyFallback = [await H.copyText('OBS-1'), execed];

  H.drawerState.items = store.slice(0, 3); H.drawerState.page = '#live'; H.drawerState.query = '';
  H.drawerUi.renderList(H.drawerEl, H.drawerState);
  m2.pageStatus = dstatus();
  H.drawerState.page = 'all';
  m2.pageKeys = [H.drawerUi.pageKey({ page_path: '/a#x' }) !== H.drawerUi.pageKey({ page_path: '/b#x' }), H.drawerUi.pageKey({ page_path: '/#live' })];
  const legacy = { id: 'OBS-009', recording_id: 'rec-l', timeline: [{}], trace_count: 1 };
  m2.legacyRemove = [(H.drawerUi.renderTrace(legacy, true).match(/data-da="remove-trace"/g) || []).length, H.drawerUi.renderTrace(legacy, false).includes('remove-trace')];
  m2.editorCounter = H.drawerUi.renderCard(store[1], { selectedId: 'OBS-002', drafts: {}, items: store }).includes('data-da="msg-count"');
  console.log(JSON.stringify(out));
})();
