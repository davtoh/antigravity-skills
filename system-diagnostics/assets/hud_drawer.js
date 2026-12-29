/* Frontier debug HUD, part 4 of 4: Right-side observation drawer + install. */
var drawerState = { open: false, filter: 'active', sort: 'id_desc', project: PAGE_PROJECT, page: 'all', query: '', selectedId: null, items: [], partial: '', pendingPickObsId: null, drafts: (H.loadDrawerDrafts ? H.loadDrawerDrafts() : {}), confirmDeleteId: null, lastUndo: null };
H.drawerState = drawerState;

function findItem(id) {
  var i;
  for (i = 0; i < drawerState.items.length; i++) if (drawerState.items[i].id === id) return drawerState.items[i];
  return null;
}
function setStatus(drawer, text, html) {
  var st = drawer && drawer.querySelector('[data-a=dstatus]');
  if (!st) return;
  if (html !== undefined) st.innerHTML = html;
  else st.textContent = text;
}
function ok(res) { return !!(res && res.http >= 200 && res.http < 300); }
function failText(res, what) { return what + ' failed (' + ((res && res.http) || '?') + '): ' + ((res && res.message) || 'error'); }
function resetView(d) {
  var sEl = d.querySelector('[data-da=search]');
  drawerState.query = ''; drawerState.page = 'all'; drawerState.project = '';
  if (sEl) sEl.value = '';
}
function showRelPreview(d, inp) {
  var box = inp && inp.closest && inp.closest('[data-obs-id]'), out = box && box.querySelector('[data-da=rel-preview]');
  if (!out) return Promise.resolve(null);
  var ids = H.parseIds(inp.value).ids, val = ids[0] || '', tok = (inp.fhTok = (inp.fhTok || 0) + 1);
  if (ids.length !== 1) { out.textContent = ids.length ? 'Enter links ' + ids.join(', ') : ''; return Promise.resolve(null); }
  var local = findItem(val);
  if (local) { out.textContent = val + ' [' + local.status + ']: ' + String(local.message || '').replace(/\s+/g, ' ').slice(0, 80); return Promise.resolve(local); }
  return H.exactPreview(val).then(function (pv) {
    if (inp.fhTok !== tok) return pv; /* a newer keystroke owns the preview: drop this stale lookup */
    out.textContent = pv ? pv.id + ' [' + pv.status + ']: ' + pv.message : val + ' not found';
    return pv;
  });
}
function syncDraft(drawer, card) {
  var id = card && card.getAttribute ? card.getAttribute('data-obs-id') : null, orig = id && findItem(id);
  if (!id || !orig) return;
  var kEl = card.querySelector('[data-da=kind]'), mEl = card.querySelector('[data-da=msg]'), sBtn = card.querySelector('[data-da=save]');
  var k = kEl ? kEl.value : orig.kind, m = mEl ? mEl.value : orig.message;
  var dirty = k !== orig.kind || m !== orig.message;
  H.drawerUi.updateCount(card, m);
  if (dirty) drawerState.drafts[id] = { kind: k, message: m };
  else delete drawerState.drafts[id];
  if (H.saveDrawerDrafts) H.saveDrawerDrafts(drawerState.drafts);
  if (H.removedShots && H.removedShots(id).length) dirty = true; /* OBS-031: marked shots are unsaved too */
  if (sBtn) { sBtn.textContent = dirty ? 'Save *' : 'Save'; sBtn.className = dirty ? 'fh-btn active' : 'fh-btn'; }
}
/* How many entries the store has for a list answer: a number, or "50+" when an older store cut the list and sent no total. */
function totalOf(res) {
  if (typeof res.total === 'number') return res.total;
  var n = typeof res.count === 'number' ? res.count : (Array.isArray(res.observations) ? res.observations.length : 0);
  return res.truncated ? n + '+' : n;
}
H.refreshCounts = function () {
  if (!H.panelEl || !H.panelEl.querySelector('[data-a=qcount]')) {
    return Promise.resolve(null);
  }
  return H.listObservations('active', 200).then(function (res) {
    if (res && res.http >= 200 && res.http < 300) {
      var n = totalOf(res);
      H.drawerUi.updateCounts(n);
      return n;
    }
    return null;
  }, function () { return null; });
};
/* Resolves with the entries, or null when the request failed or a newer one replaced it. */
H.refreshDrawer = function (keepStatus) {
  var drawer = H.drawerEl, mine;
  if (!drawer) return Promise.resolve(null);
  mine = newListRequest();
  return H.listObservations(drawerState.filter, 50, listFilters()).then(function (res) {
    if (mine !== drawerState.asked) return null;
    if (!ok(res)) { setStatus(drawer, failText(res, 'Loading observations')); return null; } // 401: wrong or missing token
    takeAnswer(res);
    countActive(res);
    if (!keepStatus || isSearching(drawer)) setStatus(drawer, listStatus(res));
    renderProjects(drawer, drawerState);
    H.drawerUi.renderList(drawer, drawerState);
    return drawerState.items;
  }, function (err) {
    if (mine === drawerState.asked) setStatus(drawer, H.unreachableText(err));
    return null;
  });
};
/* A request the browser refused never reaches the store, and fetch only says "Failed to fetch". The page's CSP is the one
   cause it reports to the page, so remember its violations for the store's origin and name them. */
var storeBlocked = '', storeOrigin = '';
try { storeOrigin = new win.URL(H.baseEndpoint, win.location.href).origin; } catch (e) { storeOrigin = ''; }
if (storeOrigin && doc.addEventListener) doc.addEventListener('securitypolicyviolation', function (e) {
  if (String(e.blockedURI || '').indexOf(storeOrigin) === 0) storeBlocked = e.effectiveDirective || e.violatedDirective || 'csp';
});
H.unreachableText = function (err) {
  var why = String((err && err.message) || err || 'no answer');
  if (storeBlocked) return 'Failed to load observations: the page\'s Content-Security-Policy (' + storeBlocked + ') blocks ' + H.baseEndpoint;
  return 'Failed to load observations: no answer from ' + H.baseEndpoint + ' (' + why + '). Is the sidecar running? ' +
    'Otherwise the browser blocked it: a cross-origin store must allow the request headers X-Diagnostics-Client and ' +
    'X-Frontier-Obs-Token (observation_routes.CORS_ALLOW_HEADERS), or Chrome asked for local network access: see the console';
};
H.toggleDrawer = function (forceOpen, keepStatus) {
  if (!H.drawerEl) return;
  drawerState.open = typeof forceOpen === 'boolean' ? forceOpen : !drawerState.open;
  H.drawerEl.hidden = !drawerState.open;
  if (H.saveSessionUi) H.saveSessionUi();
  if (drawerState.open) H.refreshDrawer(keepStatus);
};
H.onSaved = function (res) {
  if (res && res.id) { if (H.clearDrawerDraft) H.clearDrawerDraft(res.id); else delete drawerState.drafts[res.id]; }
  if (drawerState.open) H.refreshDrawer();
  else H.refreshCounts();
};
// Resolves {good, text}: add picks to a stored observation; the text names them and says when the store refused.
H.attachPicks = function (id, picks) {
  var had = H.drawerUi.elementsFor(findItem(id)), said = picks.map(function (p) { return H.pickText(p, had); }).join('; ');
  return H.patchObservation(id, { elements: H.drawerUi.mergeElements(had, picks) }).then(null, function (e) {
    return { http: 0, message: (e && e.message) || 'network' };
  }).then(function (res) {
    return ok(res) ? { good: true, text: 'Updated ' + id + '. ' + said } : { good: false, text: failText(res, 'Attach to ' + id) };
  });
};
H.onPicked = function (pick) {
  if (!drawerState.pendingPickObsId || !pick) return false;
  var obsId = drawerState.pendingPickObsId;
  drawerState.pendingPickObsId = null;
  H.attachPicks(obsId, [pick]).then(function (r) {
    H.updateUi(r.text, !r.good);
    setStatus(H.drawerEl, r.text);
    H.toggleDrawer(true, true);
  });
  return true;
};
H.buildDrawer = function () {
  if (!H.panelEl) return null;
  var d = doc.createElement('div');
  d.className = 'fh-drawer';
  d.hidden = true;
  d.innerHTML = '<div class="fh-row"><strong style="color:#fbbf24;font-size:13px">Registered Observations</strong>' +
    '<div class="fh-bar"><select class="fh-select" data-da="filter" style="width:auto;padding:3px 6px"><option value="active">Active</option><option value="open">Open</option><option value="triaged">Triaged</option><option value="in_progress">In Progress</option><option value="resolved">Resolved</option><option value="confirmed">Confirmed</option><option value="dismissed">Dismissed</option><option value="all">All</option></select>' +
    '<button type="button" class="fh-btn" data-da="export" title="Choose what to download as a JSON file">Export</button><button type="button" class="fh-btn" data-da="import" title="Add observations from an exported JSON file: you see what changes first">Import</button>' +
    '<input type="file" data-da="import-file" accept="application/json,.json" hidden>' +
    '<button type="button" class="fh-btn" data-da="refresh" title="Load the list again">Refresh</button><button type="button" class="fh-btn" data-da="close" title="Close this panel">Close</button></div></div>' + H.projectRowHtml() +
    '<div class="fh-row"><input type="search" class="fh-input" data-da="search" placeholder="Search ID, message, selector..." style="min-height:0;min-width:0;width:auto;flex:1;padding:4px 6px"><select class="fh-select fh-page-select" data-da="page" title="Filter by page"><option value="all">All pages</option></select><button type="button" class="fh-btn" data-da="sort" title="Toggle sort order">Sort: ID ↓</button></div>' +
    '<div class="fh-item" data-da="transfer" role="group" aria-label="Export or import" hidden></div><div class="fh-status" data-da="dstatus" data-a="dstatus"></div><div class="fh-list" data-a="list"></div>';
  d.addEventListener('change', function (e) {
    var da = e.target && e.target.getAttribute ? e.target.getAttribute('data-da') : null;
    if (da === 'filter') { drawerState.filter = e.target.value; H.refreshDrawer(); }
    else if (da === 'project') chooseProject(e.target.value);
    else if (da === 'page') choosePage(d, e.target.value);
    else if (da === 'kind') syncDraft(d, e.target.closest ? e.target.closest('[data-obs-id]') : null);
    else if (da === 'import-file') handleImportFile(d, e.target);
    else transferChange(d, da, e.target);
  });
  d.addEventListener('input', function (e) {
    var da = e.target && e.target.getAttribute ? e.target.getAttribute('data-da') : null;
    if (da === 'msg') syncDraft(d, e.target.closest ? e.target.closest('[data-obs-id]') : null);
    else if (da === 'rel-input') showRelPreview(d, e.target);
    else if (da === 'search') searchFor(d, String(e.target.value || ''));
  });
  d.addEventListener('click', function (e) {
    var btn = e.target && e.target.closest ? e.target.closest('[data-da]') : e.target;
    var act = btn && btn.getAttribute ? btn.getAttribute('data-da') : null;
    var id = btn && btn.getAttribute ? btn.getAttribute('data-id') : null;
    if (act) handleDrawerAction(d, act, id, btn);
  });
  H.panelEl.appendChild(d);
  H.drawerEl = d;
  return d;
};

H.hydrateDrawerSession = function () {
  var ui = H.readSession ? H.readSession().ui : null;
  var cont = H.sessionResumedText ? H.sessionResumedText() : '';
  var active = !!(H.isRecording && H.isRecording()) || !!(H.perfEnabled && H.perfEnabled());
  if (ui && ui.drawerOpen === true && H.drawerEl) {
    drawerState.open = true;
    H.drawerEl.hidden = false;
    if (cont) setStatus(H.drawerEl, cont);
    H.refreshDrawer(!!cont);
  }
  if (active && cont && H.panelEl) {
    var card = H.panelEl.querySelector ? H.panelEl.querySelector('[data-a=card]') : null;
    H.panelOpen = true;
    if (card) card.hidden = false;
    if (H.syncToggle) H.syncToggle(H.panelEl);
    if (H.saveSessionUi) H.saveSessionUi();
  }
  if (cont && H.syncSessionIndicator) H.syncSessionIndicator();
  return !!(cont || (ui && ui.drawerOpen === true));
};

H.buildPanel();
H.buildDrawer();
if (H.initDrafts) H.initDrafts();
if (H.hydrateDrawerSession) H.hydrateDrawerSession();
H.refreshCounts();
win.__FRONTIER_HUD__ = H;
