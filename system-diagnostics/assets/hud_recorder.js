/* Frontier debug HUD, part 3 of 4: Record / Stop, request tagging, timeline. */
var rec = { on: false, origFetch: null, wrappedFetch: null, origOpen: null, origSend: null, wrappedOpen: null, wrappedSend: null, origErr: null, origWarn: null, origLog: null, origPush: null, origReplace: null };
/* OBS-020: network events add `method` and, when the request never got an answer, `reason` (abort / timeout / network); never bodies. */
function failReason(err) { var n = err && err.name; return n === 'AbortError' ? 'abort' : (n === 'TimeoutError' ? 'timeout' : 'network'); }
function netExtra(method, status, started, reason) {
  var x = { method: String(method || 'GET').toUpperCase().slice(0, 10), status: status, ms: Date.now() - started };
  if (!status && reason) x.reason = reason;
  return x;
}

function clickLog(e) {
  var el = (e.composedPath && e.composedPath()[0]) || e.target;
  if (el && el.nodeType === 1 && !H.isHud(el) && !H.isPicking() && !H.isSecret(el)) H.log('click', H.selectorFor(el));
}
function navLog() { H.log('nav', H.pagePath ? H.pagePath() : win.location.pathname); }
function errLog(e) { H.log('error', (e && e.message) || 'error'); }
// OBS-043: the same words the browser's console uses. argText: a Symbol or null-prototype reason must not throw.
function rejectLog(e) { H.log('error', 'Uncaught (in promise) ' + argText(e && e.reason)); }
function wrapFetch() {
  rec.origFetch = win.fetch;
  H.rawFetch = rec.origFetch;
  rec.wrappedFetch = function (input, init) {
    var url = (input && input.url) || input, started = Date.now(), headers, opts = init || {}, method = opts.method || (input && input.method) || 'GET';
    if (String(url).indexOf(H.endpoint) !== 0 && String(url).indexOf(H.baseEndpoint + '/observations') !== 0 && H.recordingId && H.sameOrigin(url)) {
      headers = new win.Headers(opts.headers || (input && input.headers) || undefined);
      headers.set('X-Debug-Recording-Id', H.recordingId);
      opts = Object.assign({}, opts, { headers: headers });
    }
    return rec.origFetch.call(win, input, opts).then(function (r) {
      H.log('fetch', H.urlTarget(url), netExtra(method, r.status, started)); return r;
    }, function (err) { H.log('fetch', H.urlTarget(url), netExtra(method, 0, started, failReason(err))); throw err; });
  };
  win.fetch = rec.wrappedFetch;
}
H.rewireRecFetch = function (orig) { if (rec.on) rec.origFetch = orig; };
H.rewireRecXhr = function (origOpen, origSend) {
  if (!rec.on) return;
  if (typeof origOpen === 'function') rec.origOpen = origOpen;
  if (typeof origSend === 'function') rec.origSend = origSend;
};
function wrapXhr() {
  var proto = win.XMLHttpRequest && win.XMLHttpRequest.prototype;
  if (!proto) return;
  rec.origOpen = proto.open; rec.origSend = proto.send;
  rec.wrappedOpen = function () { this.__fhud_method = arguments[0]; this.__fhud_url = arguments[1]; return rec.origOpen.apply(this, arguments); };
  rec.wrappedSend = function () {
    var x = this, started = Date.now(), why = 'network';
    if (x.__fhud_url && H.sameOrigin(x.__fhud_url)) { try { x.setRequestHeader('X-Debug-Recording-Id', H.recordingId); } catch (e) { /* ignore */ } }
    if (x.__fhud_url) {
      x.addEventListener('abort', function () { why = 'abort'; });
      x.addEventListener('timeout', function () { why = 'timeout'; });
      x.addEventListener('loadend', function () { H.log('fetch', H.urlTarget(x.__fhud_url), netExtra(x.__fhud_method || '?', x.status, started, why)); });
    }
    return rec.origSend.apply(this, arguments);
  };
  proto.open = rec.wrappedOpen;
  proto.send = rec.wrappedSend;
}
function argText(a) { try { return typeof a === 'string' ? a : String(a); } catch (e) { return '[' + typeof a + ']'; } }
// Never throws into the page: a Symbol or a null-prototype object cannot be joined, so each argument is turned to text on its own.
function consoleTap(level, orig) {
  return function () {
    try { H.log('console', Array.prototype.map.call(arguments, argText).join(' ').slice(0, 200), { level: level }); } catch (e) { /* the page's call still runs */ }
    return orig.apply(win.console, arguments);
  };
}
// console.error always (dropped by the timeline when Console is off); warn and log only when "also warn / log" is on, so a page pays nothing for them otherwise.
function wrapConsole() {
  var verbose = H.recSnap && H.recSnap.console && H.recSnap.verbose;
  rec.origErr = win.console.error; rec.origWarn = verbose ? win.console.warn : null; rec.origLog = verbose ? win.console.log : null;
  win.console.error = consoleTap('error', rec.origErr);
  if (rec.origWarn) win.console.warn = consoleTap('warn', rec.origWarn);
  if (rec.origLog) win.console.log = consoleTap('log', rec.origLog);
}
function unwrapConsole() {
  win.console.error = rec.origErr;
  if (rec.origWarn) win.console.warn = rec.origWarn;
  if (rec.origLog) win.console.log = rec.origLog;
}
function wrapHistory() {
  var h = win.history;
  rec.origPush = h.pushState; rec.origReplace = h.replaceState;
  h.pushState = function () { var r = rec.origPush.apply(h, arguments); navLog(); return r; };
  h.replaceState = function () { var r = rec.origReplace.apply(h, arguments); navLog(); return r; };
}
H.onRecordRoot = function (r) { if (rec.on) r.addEventListener('click', clickLog, true); };

function beginCapture() {
  H.attachFrames();
  H.roots.forEach(function (r) { r.addEventListener('click', clickLog, true); });
  win.addEventListener('error', errLog); win.addEventListener('unhandledrejection', rejectLog);
  win.addEventListener('popstate', navLog); win.addEventListener('hashchange', navLog);
  wrapFetch(); wrapXhr(); wrapConsole(); wrapHistory();
}
H.persistRecording = function () {
  if (!H.saveSessionRecord) return false;
  if (!rec.on || !H.recordingId) return H.clearSessionRecord ? H.clearSessionRecord() : false;
  var snap = H.recSnap || null;
  return H.saveSessionRecord({
    active: true, id: H.recordingId, t0: H.t0, window: H.window || {},
    timeline: H.timeline || [], parts: Array.isArray(H.recParts) ? H.recParts : [],
    recSnap: snap, clickTiming: !!(snap && snap.click && snap.perf),
    lastPath: H.pagePath ? H.pagePath() : ''
  });
};
H.record = function () {
  if (rec.on) return H.recordingId;
  rec.on = true;
  H.recordingId = 'rec-' + H.hex(3);
  H.timeline = []; H.t0 = Date.now();
  H.window = { started_at: new Date().toISOString() };
  beginCapture();
  H.persistRecording();
  if (H.updateUi) H.updateUi('Recording ' + H.recordingId + '...');
  return H.recordingId;
};
H.hydrateRecording = function () {
  var saved = H.loadSessionRecord ? H.loadSessionRecord() : null;
  if (rec.on || !saved || saved.active !== true || !saved.id) return false;
  rec.on = true;
  H.recordingId = saved.id; H.t0 = saved.t0; H.window = saved.window || {};
  H.timeline = Array.isArray(saved.timeline) ? saved.timeline : [];
  H.recParts = Array.isArray(saved.parts) ? saved.parts : [];
  H.recSnap = saved.recSnap || (H.recOpts ? Object.assign({}, H.recOpts) : null);
  beginCapture();
  if (saved.clickTiming && H.startClickTiming) H.startClickTiming();
  if (saved.lastPath && H.pagePath && H.pagePath() !== saved.lastPath) navLog();
  if (!rec.on) return false;
  if (H.markSessionResumed) H.markSessionResumed('record', saved.lastPath || '');
  H.persistRecording();
  if (H.panelEl && H.syncRecMenu) H.syncRecMenu(H.panelEl);
  if (H.updateUi) H.updateUi('Resumed recording ' + H.recordingId + ' (' + (H.recCount ? H.recCount() : H.timeline.length) + ')');
  return true;
};
H.stop = function () {
  if (!rec.on) return null;
  rec.on = false;
  H.window.stopped_at = new Date().toISOString();
  /* The extension's page side (tap_main.js) has no hud_record_parts.js and keeps no events. */
  var parts = H.recordedParts ? H.recordedParts() : [{ id: H.recordingId, window: H.window, timeline: H.timeline }], full = !!H.window.full;
  H.pendingTraces = (Array.isArray(H.pendingTraces) ? H.pendingTraces : []).concat(parts);
  H.finished = parts[parts.length - 1];
  H.roots.forEach(function (r) { r.removeEventListener('click', clickLog, true); });
  win.removeEventListener('error', errLog); win.removeEventListener('unhandledrejection', rejectLog);
  win.removeEventListener('popstate', navLog); win.removeEventListener('hashchange', navLog);
  if (win.fetch === rec.wrappedFetch) win.fetch = rec.origFetch;
  else if (H.rewirePerfFetch) H.rewirePerfFetch(rec.origFetch);
  rec.wrappedFetch = null;
  unwrapConsole();
  win.history.pushState = rec.origPush; win.history.replaceState = rec.origReplace;
  var xp = win.XMLHttpRequest && win.XMLHttpRequest.prototype;
  if (xp && rec.wrappedOpen) {
    if (xp.open === rec.wrappedOpen) xp.open = rec.origOpen;
    else if (H.rewirePerfXhr) H.rewirePerfXhr(rec.origOpen, null);
  }
  if (xp && rec.wrappedSend) {
    if (xp.send === rec.wrappedSend) xp.send = rec.origSend;
    else if (H.rewirePerfXhr) H.rewirePerfXhr(null, rec.origSend);
  }
  rec.wrappedOpen = null; rec.wrappedSend = null; rec.origOpen = null; rec.origSend = null;
  var id = H.recordingId;
  H.recordingId = null;
  if (H.clearSessionRecord) H.clearSessionRecord();
  if (H.updateUi) H.updateUi('Stopped ' + id + ' (' + H.partsText(parts) + ')' + (full ? ': the recording is full. Log it, then Record again to go on' : ''), full);
  return id;
};
H.isRecording = function () { return rec.on; };
H.allPendingTraces = function () {
  var out = Array.isArray(H.pendingTraces) ? H.pendingTraces.slice() : [], seen = {}, i;
  for (i = 0; i < out.length; i++) if (out[i] && out[i].id) seen[out[i].id] = 1;
  if (H.finished && !H.finished.restored && H.finished.id && !seen[H.finished.id]) out.push(H.finished);
  return out;
};
H.removePendingTrace = function (rid) {
  if (Array.isArray(H.pendingTraces)) H.pendingTraces = H.pendingTraces.filter(function (t) { return t && t.id !== rid; });
  if (H.finished && (!rid || H.finished.id === rid)) {
    H.finished = (H.pendingTraces && H.pendingTraces.length) ? H.pendingTraces[H.pendingTraces.length - 1] : null;
  }
};
H.clearPendingTraces = function () { H.pendingTraces = []; H.finished = null; if (!rec.on && H.clearSessionRecord) H.clearSessionRecord(); };
H.clearTraceAction = function (rid) {
  if (rid) H.removePendingTrace(rid); else H.clearPendingTraces();
  if (H.editingId && !H.allPendingTraces().length && !H.editTraces.length) H.traceCleared = true;
  if (H.updateUi) H.updateUi('Cleared recorded trace');
};
H.pendingTraceChips = function () {
  var pts = H.allPendingTraces(), i, h = '', pt, cnt;
  for (i = 0; i < pts.length; i++) {
    pt = pts[i];
    cnt = typeof pt.count === 'number' ? pt.count : (pt.timeline ? pt.timeline.length : 0);
    h += '<span class="fh-chip" data-a="pending-trace-chip" title="' + H.htmlEsc(pt.id + H.traceSlowTitle(pt)) + '"><span class="fh-chip-label">Trace: ' + H.htmlEsc(pt.id) + ' (' + cnt + ')' + H.traceSlowLabel(pt) + '</span><button type="button" class="fh-btn" style="padding:0 4px;flex-shrink:0" data-a="clear-trace" data-rid="' + H.htmlEsc(pt.id) + '">x</button></span>';
  }
  return h;
};
/* What the store gets for one trace; `group` and `part` only for a recording in parts (OBS-052). */
H.tracePayload = function (t) {
  var out = { recording_id: t.id, window: t.window || {}, timeline: t.timeline || [] };
  if (t.group) { out.group = t.group; out.part = t.part; }
  return out;
};
/* Stored traces as the dialog lists them: the events stay in the store. */
H.traceRows = function (traces) {
  return (traces || []).map(function (t) { return { recording_id: t.recording_id, window: t.window, count: (t.timeline || []).length, slow: H.traceSlow(t) }; });
};
/* Only the first trace goes with the note: one request holds 64 KB, so each other trace gets its own (H.saveOtherTraces). */
H.applyTracesToRecord = function (rec) {
  var pts = H.allPendingTraces(), first;
  if (H.recordingId) pts = pts.concat(H.recordedParts());
  if (!pts.length) return;
  first = H.tracePayload(pts[0]);
  rec.traces = [first];
  rec.recording_id = first.recording_id; rec.window = first.window; rec.timeline = first.timeline;
};
function traceStored(id, t) {
  return H.patchObservation(id, { add_trace: H.tracePayload(t) }).then(function (res) {
    if (!(res && res.http >= 200 && res.http < 300 && Array.isArray(res.traces) && res.traces.some(function (x) { return x && x.recording_id === t.id; }))) return res || { http: 0 };
    H.removePendingTrace(t.id);
    if (H.editingId === id) H.editTraces = H.traceRows(res.traces);
    if (H.saveComposerDraft) H.saveComposerDraft();
    return null;
  }, function (err) { return { http: 0, message: (err && err.message) || 'network' }; });
}
/* One request per trace, in order. Stops at the first one the store does not take and names it and the ones after it; they stay pending. */
H.addTraces = function (id, list) {
  var chain = Promise.resolve(null);
  (list || []).forEach(function (t, i) {
    chain = chain.then(function (bad) {
      return bad || traceStored(id, t).then(function (res) {
        var names = list.slice(i).map(function (x) { return x.id; }).join(', ');
        return res && { http: res.http, message: 'not saved: ' + names + ': ' + (res.message || 'error') };
      });
    });
  });
  return chain;
};
H.saveEditWithTraces = function (editId, patch) {
  var pts = H.allPendingTraces();
  if (pts.length) patch.add_trace = H.tracePayload(pts[0]);
  else if (!H.finished && H.traceCleared && !H.removedTraces.length) { patch.recording_id = null; patch.window = null; patch.timeline = []; }
  return H.removeTraces(editId, H.removedTraces.slice()).then(function (bad) {
    return bad || H.patchObservation(editId, patch);
  }).then(function (res) {
    if (!(res && res.http >= 200 && res.http < 300)) return res;
    if (pts.length) H.removePendingTrace(pts[0].id);
    if (pts.length <= 1) return res;
    H.editTraces = H.traceRows(res.traces);
    return H.addTraces(editId, pts.slice(1)).then(function (bad) { return bad || res; });
  });
};
