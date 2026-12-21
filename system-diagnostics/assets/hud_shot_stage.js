/* Frontier debug HUD: Delete on Save for stored shots (OBS-031, D2). ES5.
   The x on a stored shot only marks it: H.shotRemovals[id] holds the marked numbers, memory only, so a reload drops them.
   The drawer card and the dialog share the set of one observation. Save sends the DELETE calls one at a time (each one
   rewrites the store's catalog), then the patch; Cancel edit or closing the card clears the set. */
H.shotRemovals = {};
H.removedShots = function (id) {
  var set = H.shotRemovals[id], out = [], k;
  for (k in set) if (Object.prototype.hasOwnProperty.call(set, k)) out.push(parseInt(k, 10));
  return out.sort(function (a, b) { return a - b; });
};
H.isShotRemoved = function (id, n) { var set = H.shotRemovals[id]; return !!(set && set[String(n)]); };
H.markShot = function (id, n) { if (id && n !== null && n !== undefined) (H.shotRemovals[id] = H.shotRemovals[id] || {})[String(n)] = true; };
H.unmarkShot = function (id, n) {
  var set = H.shotRemovals[id];
  if (!set) return;
  delete set[String(n)];
  if (!H.removedShots(id).length) delete H.shotRemovals[id];
};
H.clearRemovals = function (id) { if (id) delete H.shotRemovals[id]; };
// Drawer and dialog x: say(text, redraw) reports the mark; nothing is sent until Save.
H.removeShotAction = function (id, n, say) {
  H.markShot(id, n);
  say('Shot ' + n + ' will be deleted from ' + id + ' when you Save (Undo keeps it)', true);
};
H.undoShotAction = function (id, n, say) {
  H.unmarkShot(id, n);
  say('Kept shot ' + n + ' of ' + id, true);
};
function stageFailText(f) { return 'shot ' + f.n + ' (' + (f.http || '?') + ': ' + (f.message || 'error') + ')'; }
/* Resolves {deleted: [n], failed: [{n, http, message}], text}; the set is cleared either way, and a shot that failed stays
   stored and is named in text ('' when every DELETE worked). */
H.applyRemovals = function (id) {
  var ns = H.removedShots(id), out = { deleted: [], failed: [], text: '' }, chain = Promise.resolve();
  H.clearRemovals(id);
  ns.forEach(function (n) {
    chain = chain.then(function () { return H.deleteShot(id, n); }).then(null, function (e) {
      return { http: 0, message: (e && e.message) || 'network' };
    }).then(function (r) {
      if (r && r.http === 200) out.deleted.push(n);
      else out.failed.push({ n: n, http: r && r.http, message: r && r.message });
    });
  });
  return chain.then(function () {
    if (out.failed.length) out.text = 'Not deleted, still stored: ' + out.failed.map(stageFailText).join('; ');
    return out;
  });
};
/* Dialog Save: logObservation has already checked the message when it calls this, so a refused Save deletes nothing.
   The failure note is shown after the Save message (which would overwrite it). */
var stageNote = '', stageDeleted = 0;
var stageBaseSave = H.saveEditWithTraces;
H.saveEditWithTraces = function (editId, patch) {
  return H.applyRemovals(editId).then(function (r) {
    stageNote = r.text; stageDeleted = r.deleted.length;
    return stageBaseSave(editId, patch);
  });
};
var stageBaseLog = H.logObservation;
H.logObservation = function (kind, message) {
  var editId = H.editingId;
  stageNote = ''; stageDeleted = 0;
  return stageBaseLog(kind, message).then(function (res) {
    var note = stageNote, saved = !!(res && res.http >= 200 && res.http < 300);
    stageNote = '';
    if (note && H.updateUi) H.updateUi((saved ? 'Saved ' + editId : 'Save failed (' + ((res && res.http) || '?') + '): ' + ((res && res.message) || 'error')) + '. ' + note, true);
    if (!saved && H.editingId === editId) { /* the marks are spent: show what is stored, never a struck chip with no mark behind it */
      if (stageDeleted && H.refreshSavedShots) H.refreshSavedShots(); else if (H.renderSavedShots) H.renderSavedShots();
    }
    return res;
  });
};
