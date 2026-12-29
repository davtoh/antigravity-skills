/* Frontier debug HUD: click timing while recording (OBS-034). Uses `H`, `win` from hud_core.js; loads after hud_record_opts.js.
   With Record > Clicks > "with timing" on, each click event gets `perf`: its slowest step (script, render or request) and the numbers behind it.
   PerformanceObserver only, nothing runs while the option is off. SPIKE obs_perf_record: under 1% on a 240 ms block.
   Timing lives on the click event, so it takes no room in the timeline, and a click of an earlier part still gets its numbers. */
var RP_LINK_MS = 1000; /* work that starts later than this after a click is not linked to it */
var RP_SLOW_MS = 50;   /* below this, look at what started just after the click too */
var RP_MAX = 5000;     /* rows per kind, for the clicks of every part of a recording (OBS-052) */
var rp = { obs: [], clicks: [], event: [], frame: [], request: [] };

function rpNow() { return win.performance.now(); }
/* Path only: never a host, a query value or the content of a data: URL. */
function rpSource(url) {
  var u;
  if (!url) return '';
  try { u = new win.URL(String(url), win.location.href); } catch (e) { return ''; }
  return (u.protocol === 'http:' || u.protocol === 'https:') ? u.pathname.slice(0, 200) : u.protocol.replace(':', '');
}
/* "BUTTON#save.onclick", a script URL, or 'IMG[src="/a.png?sig=1"].onload' (the raw attribute: relative, quoted, may hold spaces). URLs become paths. */
function rpInvoker(text) {
  var t = String(text || ''), at = t.indexOf('[src='), end = t.lastIndexOf(']');
  if (at !== -1) {
    if (end < at) end = t.length;
    t = t.slice(0, at) + '[src=' + rpSource(t.slice(at + 5, end).replace(/^["']|["']$/g, '')) + ']' + t.slice(end + 1);
  } else if (/^[a-z][a-z0-9+.-]*:/i.test(t)) t = rpSource(t);
  return t.slice(0, 120);
}
function rpFrame(e) {
  var list = e.scripts || [], out = [], sum = 0, i, s;
  for (i = 0; i < list.length; i++) {
    s = list[i]; sum += s.duration;
    out.push({ start: s.startTime, ms: s.duration, forced: s.forcedStyleAndLayoutDuration || 0, name: s.sourceFunctionName || rpInvoker(s.invoker) || 'script', invoker: rpInvoker(s.invoker), source: rpSource(s.sourceURL || '') });
  }
  return { start: e.startTime, end: e.startTime + e.duration, render: Math.max(0, e.duration - sum), scripts: out };
}
function rpRequest(e) {
  var own = String(e.name).indexOf('/api/diagnostics/') !== -1 || (H.baseEndpoint && String(e.name).indexOf(H.baseEndpoint) !== -1);
  if (own || (e.initiatorType !== 'fetch' && e.initiatorType !== 'xmlhttprequest')) return null;
  return { start: e.startTime, ms: e.duration, target: H.urlTarget(e.name).slice(0, 200) };
}
function rpEvent(e) { return e.name === 'click' ? { from: e.processingStart, to: e.processingEnd, ms: e.duration } : null; }
/* Keep only rows a recorded click can use, so a page that polls for minutes cannot push out an early click's numbers. */
function rpUseful(row) {
  var from = row.from !== undefined ? row.from : row.start, to = row.to !== undefined ? row.to : (row.end !== undefined ? row.end : row.start + row.ms);
  return rp.clicks.some(function (c) { return to >= c.at - 1 && from < c.at + RP_LINK_MS; });
}
function rpTake(key, map, entries) {
  var i, row;
  for (i = 0; i < entries.length; i++) { row = map(entries[i]); if (row && rpUseful(row)) rp[key].push(row); }
  if (rp[key].length > RP_MAX) rp[key].splice(0, rp[key].length - RP_MAX);
}
function rpObserve(type, key, map, opts) {
  var known = win.PerformanceObserver.supportedEntryTypes || [], po;
  if (known.indexOf(type) === -1) return false;
  try {
    po = new win.PerformanceObserver(function (list) { rpTake(key, map, list.getEntries()); });
    po.observe(Object.assign({ type: type }, opts || {}));
  } catch (e) { return false; }
  rp.obs.push({ po: po, key: key, map: map });
  return true;
}
/* Starts the observers and returns the entry types this browser has; an empty list means no timing here. */
function rpStart() {
  var on = [];
  rp = { obs: [], clicks: [], event: [], frame: [], request: [] };
  if (typeof win.PerformanceObserver !== 'function' || !win.performance) return on;
  if (rpObserve('event', 'event', rpEvent, { durationThreshold: 16 })) on.push('event');
  if (rpObserve('long-animation-frame', 'frame', rpFrame)) on.push('long-animation-frame');
  if (rpObserve('resource', 'request', rpRequest)) on.push('resource');
  return on;
}
/* The click listener runs first; a zero timer runs after the page's own handlers, so [at, done] covers their synchronous work. */
function rpMark(ev) {
  var c = { ev: ev, at: rpNow(), done: null };
  rp.clicks.push(c);
  if (typeof win.setTimeout === 'function') win.setTimeout(function () { c.done = rpNow(); }, 0);
}
function rpLongest(list) { return list.reduce(function (best, x) { return (!best || x.ms > best.ms) ? x : best; }, null); }
function rpLinked(list, c, until) {
  return list.filter(function (x) { return x.start + x.ms >= c.at && x.start < until; }).map(function (x) {
    return Object.assign({ link: (c.done === null || x.start <= c.done) ? 'during' : 'after' }, x);
  });
}
function rpSlowest(steps) {
  var during = rpLongest(steps.filter(function (s) { return s.link === 'during'; }));
  /* A page that polls also starts requests after a click: they only count when nothing in the click itself was slow. */
  return (during && during.ms >= RP_SLOW_MS) ? during : rpLongest(steps);
}
function rpTiming(c, next) {
  var until = Math.min(next, c.at + RP_LINK_MS), scripts = [], renders = [], steps = [], out = {}, s, r, render, top, inp;
  rp.frame.forEach(function (f) {
    if (f.end <= c.at || f.start >= until) return;
    scripts = scripts.concat(rpLinked(f.scripts, c, until));
    renders.push({ step: 'render', ms: f.render, name: 'rendering', link: (c.done === null || f.start <= c.done) ? 'during' : 'after' });
  });
  s = rpSlowest(scripts); render = rpSlowest(renders); r = rpSlowest(rpLinked(rp.request.filter(function (q) { return q.start >= c.at; }), c, until));
  if (s) steps.push({ step: 'script', ms: s.ms, name: s.name, link: s.link });
  if (render) steps.push(render);
  if (r) steps.push({ step: 'request', ms: r.ms, name: r.target, link: r.link });
  top = rpSlowest(steps);
  if (!top) return null;
  out.step = top.step; out.ms = Math.round(top.ms); out.name = top.name; out.link = top.link;
  inp = rp.event.filter(function (e) { return e.from <= c.at + 1 && e.to >= c.at - 1; })[0];
  if (inp) out.inp_ms = Math.round(inp.ms);
  if (s) out.script = { name: s.name, invoker: s.invoker, source: s.source, ms: Math.round(s.ms), forced_layout_ms: Math.round(s.forced), link: s.link };
  if (render) out.render_ms = Math.round(render.ms);
  if (r) out.request = { target: r.target, ms: Math.round(r.ms), link: r.link };
  return out;
}
/* Writes `perf` onto the recorded clicks. Safe to repeat: a save while still recording fills in what is known so far. */
H.flushClickTiming = function () {
  rp.obs.forEach(function (o) { if (o.po.takeRecords) rpTake(o.key, o.map, o.po.takeRecords()); });
  rp.clicks.forEach(function (c, i) {
    var t = rpTiming(c, i + 1 < rp.clicks.length ? rp.clicks[i + 1].at : Infinity);
    if (t) c.ev.perf = t;
  });
};

/* Timed clicks of a trace: `slow` from the server list, or read from a local timeline. */
H.traceSlow = function (t) {
  if (t && Array.isArray(t.slow)) return t.slow;
  return ((t && t.timeline) || []).filter(function (ev) { return ev && ev.type === 'click' && ev.perf && ev.perf.step; }).map(function (ev) {
    return { target: ev.target, step: ev.perf.step, ms: ev.perf.ms, name: ev.perf.name };
  });
};
/* Escaped here (it goes into chip HTML); the title is escaped by its callers. */
H.traceSlowLabel = function (t) {
  var top = rpLongest(H.traceSlow(t));
  return top ? H.htmlEsc(' slowest: ' + top.step + ' ' + top.ms + ' ms') : '';
};
H.traceSlowTitle = function (t) {
  return H.traceSlow(t).map(function (a) { return '\n' + a.target + ': ' + a.step + ' ' + a.name + ' ' + a.ms + ' ms'; }).join('');
};

H.startClickTiming = function () {
  if (rp.obs.length || !(H.recSnap && H.recSnap.click && H.recSnap.perf)) return [];
  return rpStart();
};
var rpBasePush = H.pushTimeline, rpBaseRecord = H.record, rpBaseStop = H.stop, rpBaseApply = H.applyTracesToRecord, rpBaseBuild = H.buildPanel;
H.pushTimeline = function (ev) {
  var kept = rpBasePush(ev);
  if (kept && ev.type === 'click' && rp.obs.length) rpMark(ev);
  return kept;
};
H.record = function () {
  var fresh = !H.isRecording(), id = rpBaseRecord.apply(this, arguments);
  if (fresh && H.recSnap.click && H.recSnap.perf) { H.window.timing = rpStart(); if (H.persistRecording) H.persistRecording(); }
  return id;
};
H.buildPanel = function () {
  var p = rpBaseBuild();
  if (H.registerSessionFlusher && H.persistRecording) H.registerSessionFlusher('record', H.persistRecording);
  if (H.hydrateRecording) H.hydrateRecording();
  return p;
};
H.stop = function () {
  if (H.isRecording() && rp.obs.length) {
    H.flushClickTiming();
    rp.obs.forEach(function (o) { o.po.disconnect(); });
    rp.obs = [];
  }
  return rpBaseStop.apply(this, arguments);
};
H.applyTracesToRecord = function () {
  if (H.isRecording() && rp.obs.length) H.flushClickTiming();
  return rpBaseApply.apply(this, arguments);
};
