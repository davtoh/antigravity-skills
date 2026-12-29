/* Frontier debug HUD: a full recording continues in parts (OBS-052). Uses `H` from hud_core.js; loads after hud_record_opts.js.
   H.timeline and H.window are always the open part; H.recParts holds the closed ones. H.recordingId never changes while recording, so request
   headers and the extension tap carry the ID of the whole recording. Nothing is dropped: past the last part the recording stops and says so. */
H.REC_PART = 50; /* events in one part: what the store keeps per trace (observation_store.MAX_TIMELINE) */
H.REC_PARTS = 5; /* observation_traces.MAX_PARTS */
H.recParts = [];

function openPart(n) {
  return { id: H.recordingId + (n > 1 ? '-p' + n : ''), window: H.window, timeline: H.timeline, group: H.recordingId, part: n };
}
// Every part of the running recording in order. A recording that fits in one part has no group or part, as before OBS-052.
H.recordedParts = function () {
  if (!H.recParts.length) return [{ id: H.recordingId, window: H.window, timeline: H.timeline }];
  return H.recParts.concat([openPart(H.recParts.length + 1)]);
};
H.recCount = function () { return H.recParts.length * H.REC_PART + H.timeline.length; };
// All parts keep the started_at of the recording, because `t` counts from there.
function nextPart() {
  var done = openPart(H.recParts.length + 1);
  done.window = Object.assign({}, H.window, { stopped_at: new Date().toISOString() });
  H.recParts.push(done);
  H.timeline = [];
}
// False when the event is not kept: its type is off, or the recording was full and has just stopped.
H.pushTimeline = function (ev) {
  if (!H.recWants(H.recGroup(ev.type))) return false;
  if (H.timeline.length >= H.REC_PART) {
    if (H.recParts.length + 1 >= H.REC_PARTS) { H.window.full = true; H.stop(); return false; }
    nextPart();
  }
  H.timeline.push(ev);
  if (H.persistRecording) H.persistRecording();
  return true;
};
H.partsText = function (parts) {
  var n = parts.reduce(function (sum, t) { return sum + (t.timeline || []).length; }, 0);
  return n + ' events' + (parts.length > 1 ? ' in ' + parts.length + ' parts' : '');
};
// The message of a note that has only recordings.
H.traceNote = function (traces) {
  var names = [];
  traces.forEach(function (t) { var name = t.group || t.id; if (names.indexOf(name) < 0) names.push(name); });
  if (names.length > 1) return '[traces] ' + names.length + ' traces (' + names[names.length - 1] + ')';
  return '[trace] ' + names[0] + ' (' + H.partsText(traces) + ')';
};
var partsBaseRecord = H.record;
H.record = function () {
  if (!H.isRecording()) H.recParts = [];
  return partsBaseRecord.apply(this, arguments);
};
