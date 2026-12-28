/* Frontier debug HUD: Record options (OBS-020). Uses `H`, `win`, `doc` from hud_core.js; loads after hud_recorder.js.
   A Record ▾ menu chooses which event types a recording keeps (remembered per site in localStorage, locked while recording).
   How many events it keeps is in hud_record_parts.js. */
H.REC_TYPES = [['click', 'Clicks'], ['network', 'Network'], ['console', 'Console (errors)'], ['nav', 'Navigation']];
var REC_KEY = 'frontier-hud-record-options', REC_GROUP = { click: 'click', fetch: 'network', console: 'console', error: 'console', nav: 'nav' };
var REC_CSS = '.fh-rec-opts{font-size:11px;font-weight:400;line-height:normal;margin:0;padding:0;color:#f3f4f6;display:flex;align-items:center;gap:6px;white-space:nowrap;cursor:pointer;}.fh-rec-opts.fh-sub{padding-left:16px;}' +
  '.fh-rec-limits{font-size:10px;color:#9ca3af;max-width:170px;}' +
  '.fh-rec-opts input,.fh-rec-opts input:hover,.fh-rec-opts input:focus{background-color:#1f2937 !important;color:#f9fafb !important;accent-color:#f59e0b;}';

function recStorage() { try { return win.localStorage || null; } catch (e) { return null; } }
function recDefaults() { return { click: true, network: true, console: true, nav: true, verbose: false, perf: false }; }
function recLoad() {
  var o = recDefaults(), s = recStorage(), raw, k;
  try { raw = s && JSON.parse(s.getItem(REC_KEY) || 'null'); } catch (e) { raw = null; }
  if (raw && typeof raw === 'object') for (k in o) if (typeof raw[k] === 'boolean') o[k] = raw[k];
  return o;
}
H.recOpts = recLoad();
H.recSnap = null; /* the options in force for the running recording */
H.setRecOption = function (key, on) {
  var s = recStorage();
  if (!(key in H.recOpts) || H.isRecording()) return false;
  H.recOpts[key] = !!on;
  try { if (s) s.setItem(REC_KEY, JSON.stringify(H.recOpts)); } catch (e) { /* full or blocked: keep it for this page only */ }
  return true;
};
H.recGroup = function (type) { return REC_GROUP[type] || 'other'; };
H.recWants = function (group) { var o = H.recSnap || H.recOpts; return group === 'other' || o[group] !== false; };

H.recMenuHtml = function () {
  var h = '<details class="fh-menu" data-rec-menu="1"><summary class="fh-btn" title="Record options: choose what Record keeps">&#9662;</summary><div class="fh-menu-list">', i, t;
  for (i = 0; i < H.REC_TYPES.length; i++) {
    t = H.REC_TYPES[i];
    h += '<label class="fh-rec-opts"><input type="checkbox" data-rt="' + t[0] + '"> ' + H.htmlEsc(t[1]) + '</label>';
    if (t[0] === 'click') h += '<label class="fh-rec-opts fh-sub" title="Slowest step per click: script, rendering or request. Let the page settle before Stop"><input type="checkbox" data-rt="perf"> with timing</label>';
    if (t[0] === 'console') h += '<label class="fh-rec-opts fh-sub"><input type="checkbox" data-rt="verbose"> also warn / log</label>';
  }
  return h + '<span class="fh-rec-limits">Keeps up to ' + H.REC_PART * H.REC_PARTS + ' events, saved in parts of ' + H.REC_PART + '. Then it stops and says so</span></div></details>';
};
H.syncRecMenu = function (p) {
  var boxes = (p && p.querySelectorAll) ? p.querySelectorAll('input[data-rt]') : [], busy = H.isRecording(), i, k;
  for (i = 0; i < boxes.length; i++) {
    k = boxes[i].getAttribute('data-rt');
    boxes[i].checked = !!H.recOpts[k];
    boxes[i].disabled = busy || (k === 'verbose' && !H.recOpts.console) || (k === 'perf' && !H.recOpts.click);
  }
};
function recWire(p) {
  var btn = p.querySelector && p.querySelector('[data-a=rec]'), style;
  if (!btn || !btn.insertAdjacentHTML) return;
  btn.insertAdjacentHTML('afterend', H.recMenuHtml());
  style = doc.createElement('style'); style.textContent = H.scopeCss(REC_CSS);
  if (p.appendChild) p.appendChild(style);
  H.syncRecMenu(p);
  p.addEventListener('change', function (e) {
    var t = e.target, k = t && t.getAttribute ? t.getAttribute('data-rt') : null;
    if (!k) return;
    H.setRecOption(k, t.checked);
    H.syncRecMenu(p);
  });
}
var recBaseBuild = H.buildPanel, recBaseRecord = H.record, recBaseStop = H.stop;
H.buildPanel = function () { var p = recBaseBuild(); recWire(p); return p; };
H.record = function () {
  if (!H.isRecording()) H.recSnap = Object.assign({}, H.recOpts);
  var id = recBaseRecord.apply(this, arguments);
  H.window.types = H.REC_TYPES.map(function (t) { return t[0]; }).filter(function (g) { return H.recSnap[g]; });
  if (H.recSnap.console && H.recSnap.verbose) H.window.console_levels = ['error', 'warn', 'log'];
  if (H.panelEl) H.syncRecMenu(H.panelEl);
  return id;
};
H.stop = function () {
  var id = recBaseStop.apply(this, arguments);
  H.recSnap = null;
  if (H.panelEl) H.syncRecMenu(H.panelEl);
  return id;
};
