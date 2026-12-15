/* Frontier debug HUD, part 4 of 4: Right-side observation drawer + install. */
var drawerState = { open: false, filter: 'active', sort: 'id_desc', page: 'all', query: '', selectedId: null, items: [], pendingPickObsId: null, drafts: (H.loadDrawerDrafts ? H.loadDrawerDrafts() : {}), confirmDeleteId: null, lastUndo: null };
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
  drawerState.query = ''; drawerState.page = 'all';
  if (sEl) sEl.value = '';
}
function showRelPreview(d, inp) {
  var box = inp && inp.closest && inp.closest('[data-obs-id]'), out = box && box.querySelector('[data-da=rel-preview]');
  if (!out) return Promise.resolve(null);
  var val = String(inp.value || '').replace(/^\s+|\s+$/g, '').toUpperCase(), tok = (inp.fhTok = (inp.fhTok || 0) + 1);
  if (!/^OBS-\d+$/.test(val)) { out.textContent = ''; return Promise.resolve(null); }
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
  if (sBtn) { sBtn.textContent = dirty ? 'Save *' : 'Save'; sBtn.className = dirty ? 'fh-btn active' : 'fh-btn'; }
}
H.refreshCounts = function () {
  if (!H.panelEl || (!H.panelEl.querySelector('[data-a=count]') && !H.panelEl.querySelector('[data-a=qcount]'))) {
    return Promise.resolve(null);
  }
  return H.listObservations('active', 200).then(function (res) {
    if (res && res.http >= 200 && res.http < 300) {
      var n = typeof res.count === 'number' ? res.count : (Array.isArray(res.observations) ? res.observations.length : 0);
      H.drawerUi.updateCounts(n);
      return n;
    }
    return null;
  }, function () { return null; });
};
H.refreshDrawer = function (keepStatus) {
  var drawer = H.drawerEl;
  if (!drawer) return Promise.resolve([]);
  return H.listObservations(drawerState.filter, 50).then(function (res) {
    drawerState.items = (res && Array.isArray(res.observations)) ? res.observations : [];
    if (drawerState.filter === 'active') H.drawerUi.updateCounts(drawerState.items.length);
    else H.refreshCounts();
    if (!keepStatus) setStatus(drawer, drawerState.items.length + ' ' + drawerState.filter);
    H.drawerUi.renderList(drawer, drawerState);
    return drawerState.items;
  }, function () {
    setStatus(drawer, 'Failed to load observations');
    return [];
  });
};
H.toggleDrawer = function (forceOpen) {
  if (!H.drawerEl) return;
  drawerState.open = typeof forceOpen === 'boolean' ? forceOpen : !drawerState.open;
  H.drawerEl.hidden = !drawerState.open;
  if (drawerState.open) H.refreshDrawer();
};
H.onSaved = function (res) {
  if (res && res.id) { if (H.clearDrawerDraft) H.clearDrawerDraft(res.id); else delete drawerState.drafts[res.id]; }
  if (drawerState.open) H.refreshDrawer();
  else H.refreshCounts();
};
H.onPicked = function (pick) {
  if (!drawerState.pendingPickObsId || !pick) return false;
  var obsId = drawerState.pendingPickObsId, item = findItem(obsId);
  drawerState.pendingPickObsId = null;
  var merged = H.drawerUi.mergeElements(H.drawerUi.elementsFor(item), [pick]);
  H.patchObservation(obsId, { elements: merged }).then(function () {
    if (H.updateUi) H.updateUi('Attached element to ' + obsId);
    H.toggleDrawer(true);
  });
  return true;
};
function handleDrawerAction(d, act, id, btn) {
  if (act === 'close') { H.toggleDrawer(false); return; }
  if (act === 'refresh') { H.refreshDrawer(); return; }
  if (act === 'sort') {
    var order = ['id_desc', 'id_asc', 'recent'];
    drawerState.sort = order[(order.indexOf(drawerState.sort) + 1) % order.length];
    if (btn) btn.textContent = H.drawerUi.sortLabel(drawerState.sort);
    H.drawerUi.renderList(d, drawerState);
    return;
  }
  if (act === 'export') { exportObservations(d); return; }
  if (act === 'import') {
    var fi = d.querySelector('[data-da=import-file]');
    if (fi) { fi.value = ''; if (fi.click) fi.click(); }
    return;
  }
  if (act === 'undo' && drawerState.lastUndo) {
    var u = drawerState.lastUndo;
    drawerState.lastUndo = null;
    H.patchObservation(u.id, { status: u.prevStatus || 'open' }).then(function () {
      setStatus(d, 'Reopened ' + u.id);
      H.refreshDrawer(true);
    });
    return;
  }
  if (act === 'jump-rel' && id) {
    drawerState.selectedId = id;
    var tgt = findItem(id);
    resetView(d);
    if (tgt) { H.drawerUi.renderList(d, drawerState); H.drawerUi.focusCard(d, id); return; }
    drawerState.filter = 'all';
    var fEl = d.querySelector('[data-da=filter]');
    if (fEl) fEl.value = 'all';
    H.refreshDrawer().then(function () { H.drawerUi.focusCard(d, id); });
    return;
  }
  if (act === 'copy-id' && id) {
    H.copyText(id).then(function (ok) { setStatus(d, ok ? 'Copied ' + id : 'Copy failed: select ' + id + ' manually'); });
    var relIn = drawerState.selectedId && d.querySelector('[data-obs-id="' + drawerState.selectedId + '"] [data-da=rel-input]');
    if (relIn && drawerState.selectedId !== id) { relIn.value = id; showRelPreview(d, relIn); }
    return;
  }
  if (act === 'link-new' && id) {
    if (!H.openFollowUp(id)) setStatus(d, H.editingId ? 'Finish or cancel editing ' + H.editingId + ' before using Link New' : 'Cannot start a linked follow-up for ' + id);
    return;
  }
  if (act === 'remove-trace' && id) {
    H.patchObservation(id, { remove_trace: btn.getAttribute('data-rid') }).then(function (res) {
      if (!ok(res)) { setStatus(d, failText(res, 'Remove trace')); return; }
      setStatus(d, 'Removed trace from ' + id); H.refreshDrawer(true);
    });
    return;
  }
  if (act === 'select' && id) {
    drawerState.selectedId = drawerState.selectedId === id ? null : id;
    drawerState.confirmDeleteId = null;
    H.drawerUi.renderList(d, drawerState);
    return;
  }
  if (!id) return;
  var card = d.querySelector('[data-obs-id="' + id + '"]'), item = findItem(id);
  if (act === 'save' && card) {
    var kEl = card.querySelector('[data-da=kind]'), mEl = card.querySelector('[data-da=msg]'), mVal = mEl ? mEl.value : '';
    var mLen = String(mVal).replace(/^\s+|\s+$/g, '').length;
    if (mLen > H.MAX_MESSAGE) { setStatus(d, 'Message is ' + mLen + '/' + H.MAX_MESSAGE + ' chars: shorten it before saving (nothing was truncated)'); return; }
    H.patchObservation(id, { kind: kEl ? kEl.value : 'note', message: mVal }).then(function (res) {
      if (!ok(res)) { setStatus(d, failText(res, 'Save')); return; }
      if (H.clearDrawerDraft) H.clearDrawerDraft(id); else delete drawerState.drafts[id];
      setStatus(d, 'Updated ' + id);
      H.refreshDrawer(true);
    });
  } else if (act === 'open' && item) {
    var dr = drawerState.drafts[id];
    H.openInComposer({
      id: item.id, kind: dr ? dr.kind : item.kind, message: dr ? dr.message : item.message,
      elements: H.drawerUi.elementsFor(item), selector: item.selector, rect: item.rect, attrs: item.attrs,
      recording_id: item.recording_id, window: item.window, timeline: item.timeline, trace_count: item.trace_count, traces: item.traces
    });
  } else if (act === 'attach-pick') {
    var picks = H.activePicks();
    if (picks.length) {
      var nextEls = H.drawerUi.mergeElements(H.drawerUi.elementsFor(item), picks);
      H.patchObservation(id, { elements: nextEls }).then(function () {
        H.clearPicks();
        setStatus(d, 'Attached element to ' + id);
        if (H.updateUi) H.updateUi();
        H.refreshDrawer(true);
      });
    } else {
      drawerState.pendingPickObsId = id;
      H.toggleDrawer(false);
      H.pick();
    }
  } else if (act === 'capture' || act === 'capture-full') { H.captureAction(item, act === 'capture-full', function (t, again) { setStatus(d, t); if (again) H.refreshDrawer(true); });
  } else if (act === 'remove-shot') { H.removeShotAction(id, btn.getAttribute('data-n'), function (t, again) { setStatus(d, t); if (again) H.refreshDrawer(true); });
  } else if (act === 'remove-el' && item) {
    var idx = parseInt(btn.getAttribute('data-idx'), 10), curEls = H.drawerUi.elementsFor(item).slice();
    if (idx >= 0 && idx < curEls.length) curEls.splice(idx, 1);
    H.patchObservation(id, { elements: curEls }).then(function () {
      setStatus(d, 'Removed element from ' + id);
      H.refreshDrawer(true);
    });
  } else if (act === 'link-rel' && card && item) {
    var inp = card.querySelector('[data-da=rel-input]'), val = String((inp && inp.value) || '').replace(/^\s+|\s+$/g, '').toUpperCase();
    if (!/^OBS-\d+$/.test(val) || val === id.toUpperCase()) { setStatus(d, val === id.toUpperCase() ? 'Cannot link observation to itself' : 'Enter a valid ID like OBS-001'); return; }
    var nextRels = (Array.isArray(item.related_ids) ? item.related_ids.slice() : []);
    if (nextRels.indexOf(val) >= 0) { setStatus(d, val + ' is already linked to ' + id); return; }
    nextRels.push(val);
    H.patchObservation(id, { related_ids: nextRels }).then(function (res) {
      if (!ok(res)) { setStatus(d, failText(res, 'Link')); return; }
      setStatus(d, 'Linked ' + val + ' to ' + id);
      H.refreshDrawer(true);
    });
  } else if (act === 'unlink-rel' && item) {
    var rel = btn.getAttribute('data-rel'), kept = (item.related_ids || []).filter(function (r) { return r !== rel; });
    H.patchObservation(id, { related_ids: kept }).then(function () {
      setStatus(d, 'Unlinked ' + rel);
      H.refreshDrawer(true);
    });
  } else if (act === 'attach-trace') {
    if (H.isRecording && H.isRecording() && H.stop) H.stop();
    var pts = H.allPendingTraces ? H.allPendingTraces() : (H.finished ? [H.finished] : []);
    if (!pts.length) { setStatus(d, 'Record a trace first, then click Attach Trace'); return; }
    H.addTraces(id, pts).then(function (bad) {
      if (bad) { setStatus(d, failText(bad, 'Attach trace') + ' (recording kept; retry)'); return; }
      setStatus(d, (pts.length > 1 ? 'Attached ' + pts.length + ' traces to ' : 'Attached trace to ') + id);
      if (H.updateUi) H.updateUi();
      H.refreshDrawer(true);
    });
  } else if (act === 'dismiss') {
    drawerState.lastUndo = { id: id, prevStatus: (item && item.status) || 'open' };
    H.patchObservation(id, { status: 'dismissed' }).then(function () {
      setStatus(d, '', 'Dismissed ' + H.htmlEsc(id) + ' <button type="button" class="fh-btn" style="padding:1px 6px;margin-left:6px" data-da="undo">Undo</button>');
      H.refreshDrawer(true);
    });
  } else if (act === 'confirm') {
    drawerState.lastUndo = null;
    H.patchObservation(id, { status: 'confirmed' }).then(function () {
      setStatus(d, 'Confirmed ' + id);
      H.refreshDrawer(true);
    });
  } else if (act === 'reopen') {
    drawerState.lastUndo = null;
    H.patchObservation(id, { status: 'open' }).then(function () {
      setStatus(d, 'Reopened ' + id);
      H.refreshDrawer(true);
    });
  } else if (act === 'delete' || act === 'delete-cancel') {
    drawerState.confirmDeleteId = act === 'delete' ? id : null;
    H.drawerUi.renderList(d, drawerState);
  } else if (act === 'delete-confirm') {
    drawerState.confirmDeleteId = null;
    H.deleteObservation(id).then(function () {
      if (H.clearDrawerDraft) H.clearDrawerDraft(id); else delete drawerState.drafts[id];
      if (drawerState.selectedId === id) drawerState.selectedId = null;
      setStatus(d, 'Deleted ' + id);
      H.refreshDrawer(true);
    });
  }
}
H.buildDrawer = function () {
  if (!H.panelEl) return null;
  var d = doc.createElement('div');
  d.className = 'fh-drawer';
  d.hidden = true;
  d.innerHTML = '<div class="fh-row"><strong style="color:#fbbf24;font-size:13px">Registered Observations</strong>' +
    '<div class="fh-bar"><select class="fh-select" data-da="filter" style="width:auto;padding:3px 6px"><option value="active">Active</option><option value="open">Open</option><option value="triaged">Triaged</option><option value="in_progress">In Progress</option><option value="resolved">Resolved</option><option value="confirmed">Confirmed</option><option value="dismissed">Dismissed</option><option value="all">All</option></select>' +
    '<button type="button" class="fh-btn" data-da="export">Export</button><button type="button" class="fh-btn" data-da="import">Import</button>' +
    '<input type="file" data-da="import-file" accept="application/json,.json" hidden>' +
    '<button type="button" class="fh-btn" data-da="refresh">Refresh</button><button type="button" class="fh-btn" data-da="close">Close</button></div></div>' +
    '<div class="fh-row"><input type="search" class="fh-input" data-da="search" placeholder="Search ID, message, selector..." style="min-height:0;min-width:0;width:auto;flex:1;padding:4px 6px"><select class="fh-select fh-page-select" data-da="page" title="Filter by page"><option value="all">All pages</option></select><button type="button" class="fh-btn" data-da="sort" title="Toggle sort order">Sort: ID ↓</button></div>' +
    '<div class="fh-status" data-da="dstatus" data-a="dstatus"></div><div class="fh-list" data-a="list"></div>';
  d.addEventListener('change', function (e) {
    var da = e.target && e.target.getAttribute ? e.target.getAttribute('data-da') : null;
    if (da === 'filter') { drawerState.filter = e.target.value; H.refreshDrawer(); }
    else if (da === 'page') { drawerState.page = e.target.value || 'all'; H.drawerUi.renderList(d, drawerState); }
    else if (da === 'kind') syncDraft(d, e.target.closest ? e.target.closest('[data-obs-id]') : null);
    else if (da === 'import-file') handleImportFile(d, e.target);
  });
  d.addEventListener('input', function (e) {
    var da = e.target && e.target.getAttribute ? e.target.getAttribute('data-da') : null;
    if (da === 'msg') syncDraft(d, e.target.closest ? e.target.closest('[data-obs-id]') : null);
    else if (da === 'rel-input') showRelPreview(d, e.target);
    else if (da === 'search') { drawerState.query = String(e.target.value || ''); H.drawerUi.renderList(d, drawerState); }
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

H.buildPanel();
H.buildDrawer();
if (H.initDrafts) H.initDrafts();
H.refreshCounts();
win.__FRONTIER_HUD__ = H;
