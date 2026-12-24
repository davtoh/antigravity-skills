/* Frontier debug HUD: save recordings one trace per request (OBS-052). Loads after hud_parking.js, so a card it brings back is parked again
   when a trace was refused. Log posts the note with the first trace and hud_core.js calls H.saveOtherTraces for the rest, before it blanks the
   dialog: a reload in between finds the traces that were not stored in the draft. */
var tracesLeft = null; /* {id, traces, message, entry}: what the store did not take from the last Log */

H.saveOtherTraces = function (res, traces, record) {
  /* A deduplicated POST may have kept the entry's own traces and not this one: send it again, the store replaces by recording_id. */
  var rest = res.deduplicated ? traces : traces.slice(1);
  tracesLeft = null;
  if (!res.deduplicated && traces.length) H.removePendingTrace(traces[0].id);
  return H.addTraces(res.id, rest).then(function (bad) {
    var pending = H.allPendingTraces();
    if (bad) tracesLeft = { id: res.id, message: bad.message, entry: Object.assign({}, record, { id: res.id }), traces: rest.filter(function (t) { return pending.indexOf(t) >= 0; }) };
  });
};
// The stored entry as it is now, or what was sent when the store does not answer.
function storedEntry(left) {
  return H.getObservation(left.id).then(function (e) { return e && e.http === 200 && e.id === left.id ? e : left.entry; }, function () { return left.entry; });
}
function reopenWithLeft(left) {
  return storedEntry(left).then(function (e) {
    H.openInComposer(Object.assign({}, e, { traces: H.traceRows(e.traces) }));
    H.pendingTraces = left.traces; H.finished = left.traces[left.traces.length - 1];
    H.updateUi('Saved ' + left.id + ', ' + left.message + '. Kept here, Save tries again', true);
  });
}
var tracesBaseLog = H.logObservation;
H.logObservation = function (kind, message) {
  tracesLeft = null;
  return tracesBaseLog(kind, message).then(function (res) {
    var left = tracesLeft;
    tracesLeft = null;
    if (!left) return res;
    res.traces_left = left.traces.length;
    return reopenWithLeft(left).then(function () { return res; });
  });
};
