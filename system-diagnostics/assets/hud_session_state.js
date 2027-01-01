/* Frontier debug HUD: versioned sessionStorage envelope for MPA reload persistence (OBS-010).
   ES5, zero dependencies, no side effects when sessionStorage is empty or blocked.
   Stores UI state (panelOpen, activeTab, drawerOpen), lightweight draft metadata, active Record
   state + closed parts, and opt-in Perf Monitor toggle + rolling samples across page loads. */
var SESSION_VERSION = 1;
var SESSION_KEY_PREFIX = 'frontier_hud_session_v1:';
var SESSION_MAX_SAMPLES = 200;
var SESSION_MAX_FPS = 60;
var sessionFlushers = {};
var sessionUnloadBound = false;
var sessionResumed = { record: false, perf: false, fromPath: '' };

function sessionStore() {
  try { return win.sessionStorage || null; } catch (e) { return null; }
}
function sessionKey() {
  var orig = (win.location && win.location.origin) ? String(win.location.origin) : 'default';
  var proj = win.__FRONTIER_OBS_PROJECT__ ? String(win.__FRONTIER_OBS_PROJECT__) : '';
  return SESSION_KEY_PREFIX + orig + (proj ? ':' + proj : '');
}
function emptyEnvelope() {
  return { v: SESSION_VERSION, ui: null, draft: null, record: null, perf: null, updatedAt: 0 };
}
function isEnvelopeEmpty(env) {
  return !env || (!env.ui && !env.draft && !env.record && !env.perf);
}
function clampArr(arr, maxLen) {
  if (!Array.isArray(arr)) return [];
  var out = arr.filter(function (v) { return typeof v === 'number' && isFinite(v); });
  return out.length > maxLen ? out.slice(out.length - maxLen) : out;
}
function clonePlain(obj) {
  try { return JSON.parse(JSON.stringify(obj)); } catch (e) { return null; }
}
function sanitizePart(part, maxEv) {
  if (!part || typeof part !== 'object' || !Array.isArray(part.timeline)) return null;
  var out = {
    id: String(part.id || ''),
    window: (part.window && typeof part.window === 'object') ? clonePlain(part.window) : {},
    timeline: part.timeline.slice(0, maxEv)
  };
  if (part.group) { out.group = String(part.group); out.part = Number(part.part) || 1; }
  return out.id ? out : null;
}
function sanitizeRecord(rec) {
  if (!rec || typeof rec !== 'object' || rec.active !== true || !rec.id) return null;
  var maxEv = H.REC_PART || 50, maxParts = H.REC_PARTS || 5, rawParts = Array.isArray(rec.parts) ? rec.parts : [];
  var parts = [], i, p;
  for (i = 0; i < rawParts.length && parts.length < maxParts; i++) {
    p = sanitizePart(rawParts[i], maxEv);
    if (p) parts.push(p);
  }
  var tl = Array.isArray(rec.timeline) ? rec.timeline.slice(0, maxEv) : [];
  return {
    active: true,
    id: String(rec.id),
    t0: (typeof rec.t0 === 'number' && isFinite(rec.t0)) ? rec.t0 : Date.now(),
    window: (rec.window && typeof rec.window === 'object') ? clonePlain(rec.window) : {},
    timeline: clonePlain(tl) || [],
    parts: clonePlain(parts) || [],
    recSnap: (rec.recSnap && typeof rec.recSnap === 'object') ? clonePlain(rec.recSnap) : null,
    clickTiming: !!rec.clickTiming,
    lastPath: typeof rec.lastPath === 'string' ? rec.lastPath : ''
  };
}
function sanitizePerf(perf) {
  if (!perf || typeof perf !== 'object' || perf.on !== true) return null;
  return {
    on: true,
    elapsedMs: Math.max(0, Number(perf.elapsedMs) || 0),
    longTasks: Math.max(0, Number(perf.longTasks) || 0),
    ltTotalMs: Math.max(0, Number(perf.ltTotalMs) || 0),
    ltMaxMs: Math.max(0, Number(perf.ltMaxMs) || 0),
    frameDeltas: clampArr(perf.frameDeltas, SESSION_MAX_FPS),
    fpsSamples: clampArr(perf.fpsSamples, SESSION_MAX_FPS),
    fetchLat: clampArr(perf.fetchLat, SESSION_MAX_SAMPLES),
    fetchCount: Math.max(0, Number(perf.fetchCount) || 0),
    xhrLat: clampArr(perf.xhrLat, SESSION_MAX_SAMPLES),
    xhrCount: Math.max(0, Number(perf.xhrCount) || 0),
    wsCount: Math.max(0, Number(perf.wsCount) || 0),
    server: (perf.server && typeof perf.server === 'object') ? clonePlain(perf.server) : null
  };
}
H.readSession = function () {
  var st = sessionStore(), raw, parsed;
  if (!st || !st.getItem) return emptyEnvelope();
  try { raw = st.getItem(sessionKey()); parsed = raw ? JSON.parse(raw) : null; } catch (e) { return emptyEnvelope(); }
  if (!parsed || typeof parsed !== 'object' || parsed.v !== SESSION_VERSION) return emptyEnvelope();
  return {
    v: SESSION_VERSION,
    ui: (parsed.ui && typeof parsed.ui === 'object') ? parsed.ui : null,
    draft: (parsed.draft && typeof parsed.draft === 'object') ? parsed.draft : null,
    record: sanitizeRecord(parsed.record),
    perf: sanitizePerf(parsed.perf),
    updatedAt: Number(parsed.updatedAt) || 0
  };
};
H.writeSession = function (env) {
  var st = sessionStore(), clean;
  if (!st) return false;
  try {
    if (isEnvelopeEmpty(env)) { if (st.removeItem) st.removeItem(sessionKey()); return true; }
    if (!st.setItem) return false;
    clean = clonePlain(env);
    if (!clean) return false;
    clean.v = SESSION_VERSION;
    clean.updatedAt = Date.now();
    st.setItem(sessionKey(), JSON.stringify(H.scrub ? H.scrub(clean) : clean));
    return true;
  } catch (e) { return false; }
};
H.patchSession = function (partial) {
  var env = H.readSession(), k;
  if (!partial || typeof partial !== 'object') return false;
  for (k in partial) {
    if (Object.prototype.hasOwnProperty.call(partial, k) && k !== 'v' && k !== 'updatedAt') env[k] = partial[k];
  }
  return H.writeSession(env);
};
H.clearSession = function () {
  var st = sessionStore();
  try { if (st && st.removeItem) st.removeItem(sessionKey()); } catch (e) { /* blocked storage */ }
};
H.saveSessionUi = function () {
  var tab = String(H.activeTab || 'composer');
  var drawerOpen = !!(H.drawerState && H.drawerState.open);
  var open = !!H.panelOpen;
  if (!open && !drawerOpen && tab === 'composer') return H.patchSession({ ui: null });
  return H.patchSession({ ui: { panelOpen: open, activeTab: tab, drawerOpen: drawerOpen } });
};
H.setActiveTab = function (tab) {
  H.activeTab = String(tab || 'composer');
  return H.saveSessionUi();
};
H.hydrateSessionUi = function (p) {
  var ui = H.readSession().ui, card = p && p.querySelector ? p.querySelector('[data-a=card]') : null;
  if (!ui) return false;
  H.panelOpen = !!ui.panelOpen;
  if (typeof ui.activeTab === 'string' && ui.activeTab) H.activeTab = ui.activeTab;
  if (card) card.hidden = !H.panelOpen;
  if (H.syncToggle && p) H.syncToggle(p);
  return true;
};
H.saveSessionDraftMeta = function () {
  if (H._restoringDraft) return false;
  var p = H.panelEl, msgEl = p && p.querySelector ? p.querySelector('[data-a=msg]') : null;
  var kindEl = p && p.querySelector ? p.querySelector('[data-a=kind]') : null;
  var msgVal = msgEl ? String(msgEl.value || '') : '', hasMsg = !!msgVal.replace(/^\s+|\s+$/g, '');
  var picks = H.activePicks ? H.activePicks() : [], rels = Array.isArray(H.pendingRelated) ? H.pendingRelated : [];
  var kind = kindEl ? String(kindEl.value || 'note') : 'note';
  if (!hasMsg && !H.editingId && !picks.length && !rels.length && kind === 'note') return H.patchSession({ draft: null });
  return H.patchSession({ draft: { editingId: H.editingId || null, kind: kind, hasMessage: hasMsg, pickCount: picks.length, relatedCount: rels.length } });
};
H.clearSessionDraft = function () { return H.patchSession({ draft: null }); };
H.clearSessionAfterSave = function () {
  sessionResumed.record = false;
  H.patchSession({ draft: null, record: null });
  H.saveSessionUi();
  if (H.syncSessionIndicator) H.syncSessionIndicator();
};
H.markSessionResumed = function (kind, fromPath) {
  if (kind === 'record') {
    sessionResumed.record = true;
    if (typeof fromPath === 'string' && fromPath) sessionResumed.fromPath = fromPath;
  } else if (kind === 'perf') sessionResumed.perf = true;
};
H.getSessionResumed = function () {
  return { record: !!sessionResumed.record, perf: !!sessionResumed.perf, fromPath: sessionResumed.fromPath || '' };
};
H.clearSessionResumed = function () {
  sessionResumed.record = false; sessionResumed.perf = false; sessionResumed.fromPath = '';
  if (H.syncSessionIndicator) H.syncSessionIndicator();
};
H.sessionResumedText = function () {
  var recOn = !!(sessionResumed.record && H.isRecording && H.isRecording());
  var perfOn = !!(sessionResumed.perf && H.perfEnabled && H.perfEnabled());
  if (!recOn && !perfOn) return '';
  var parts = [], count = H.recCount ? H.recCount() : (Array.isArray(H.timeline) ? H.timeline.length : 0);
  if (recOn) parts.push('Record ' + (H.recordingId || '') + ' (' + count + ')');
  if (perfOn) parts.push('Perf');
  var from = sessionResumed.fromPath && H.pagePath && sessionResumed.fromPath !== H.pagePath()
    ? ' from ' + sessionResumed.fromPath : '';
  return 'Resumed' + from + ': ' + parts.join(' + ');
};
H.saveSessionRecord = function (rec) { return H.patchSession({ record: sanitizeRecord(rec) }); };
H.loadSessionRecord = function () { return H.readSession().record; };
H.clearSessionRecord = function () {
  sessionResumed.record = false;
  var ok = H.patchSession({ record: null });
  if (H.syncSessionIndicator) H.syncSessionIndicator();
  return ok;
};
H.saveSessionPerf = function (perf) { return H.patchSession({ perf: sanitizePerf(perf) }); };
H.loadSessionPerf = function () { return H.readSession().perf; };
H.clearSessionPerf = function () {
  sessionResumed.perf = false;
  var ok = H.patchSession({ perf: null });
  if (H.syncSessionIndicator) H.syncSessionIndicator();
  return ok;
};
H.capturePerfSession = function (st, now, maxFps, maxSamples) {
  if (!st || !st.on) return null;
  return {
    on: true, elapsedMs: Math.max(0, Math.round(now - st.startedAt)),
    longTasks: st.longTasks, ltTotalMs: st.ltTotalMs, ltMaxMs: st.ltMaxMs,
    frameDeltas: st.frameDeltas.slice(-maxFps), fpsSamples: st.fpsSamples.slice(-maxFps),
    fetchLat: st.fetchLat.slice(-maxSamples), fetchCount: st.fetchCount,
    xhrLat: st.xhrLat.slice(-maxSamples), xhrCount: st.xhrCount,
    wsCount: st.wsCount, server: st.server ? Object.assign({}, st.server) : null
  };
};
H.restorePerfSession = function (st, saved, now) {
  if (!st || !saved || saved.on !== true) return false;
  st.on = true; st.startedAt = now - (saved.elapsedMs || 0);
  st.longTasks = saved.longTasks || 0; st.ltTotalMs = saved.ltTotalMs || 0; st.ltMaxMs = saved.ltMaxMs || 0;
  st.frameDeltas = saved.frameDeltas || []; st.fpsSamples = saved.fpsSamples || [];
  st.fetchLat = saved.fetchLat || []; st.fetchCount = saved.fetchCount || 0;
  st.xhrLat = saved.xhrLat || []; st.xhrCount = saved.xhrCount || 0;
  st.wsCount = saved.wsCount || 0; st.wsHits = []; st.server = saved.server || null;
  H.markSessionResumed('perf');
  return true;
};
H.flushSessionState = function () {
  var k;
  for (k in sessionFlushers) {
    if (Object.prototype.hasOwnProperty.call(sessionFlushers, k)) {
      try { sessionFlushers[k](); } catch (e) { /* keep remaining flushers running */ }
    }
  }
};
function bindSessionUnload() {
  if (sessionUnloadBound || !win.addEventListener) return;
  sessionUnloadBound = true;
  win.addEventListener('pagehide', H.flushSessionState);
  win.addEventListener('beforeunload', H.flushSessionState);
}
H.registerSessionFlusher = function (name, fn) {
  if (name && typeof fn === 'function') sessionFlushers[name] = fn;
  bindSessionUnload();
};
