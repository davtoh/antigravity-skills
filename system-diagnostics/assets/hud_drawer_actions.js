/* Frontier debug HUD: drawer button actions (hoisted into the shared bundle scope; uses drawerState, findItem, setStatus, ok, failText, resetView and showRelPreview from hud_drawer.js). ES5. */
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
      recording_id: item.recording_id, window: item.window, timeline: item.timeline, trace_count: item.trace_count, traces: item.traces, screenshots: item.screenshots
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
