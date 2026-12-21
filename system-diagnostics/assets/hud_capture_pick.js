/* Frontier debug HUD: which picked elements Capture picked shoots (OBS-032, D3). ES5, shared bundle scope (H, win, doc).
   Each uploaded shot records the selector it was taken from (hud_capture.js sends it, the store keeps it). Capture picked skips a
   picked selector that already has a shot, so a second click on the same picks shoots nothing and says so. Old shots without a
   selector never match, a shot marked for removal (hud_shot_stage.js) no longer counts, and agent requests (hud_requests.js)
   pass no shot_selectors, so they always shoot what they asked for. */
var CAP_MAX_TARGETS = 5;
// The store keeps a shot's selector trimmed and cut at 500 chars (observation_screenshots.py MAX_SELECTOR): compare the same way.
function capSelKey(sel) { return String(sel || '').replace(/^\s+|\s+$/g, '').slice(0, 500); }
function capPicked(item) {
  return (item && item.elements && item.elements.length) ? item.elements : ((item && item.selector) ? [{ selector: item.selector }] : []);
}
// Selectors that already have a shot on `id`: stored (minus those marked for removal), uploading, and queued (a new dialog observation).
H.shotSelectors = function (id, stored, queued) {
  var out = [];
  function add(sel) { sel = capSelKey(sel); if (sel && out.indexOf(sel) < 0) out.push(sel); }
  (stored || []).forEach(function (s) { if (s && !(id && H.isShotRemoved && H.isShotRemoved(id, s.n))) add(s.selector); });
  ((id && H.upShots && H.upShots[id]) || []).forEach(function (u) { if (u.state === 'uploading' && u.shot) add(u.shot.selector); });
  (queued || []).forEach(function (s) { if (s) add(s.selector); });
  return out;
};
/* {targets: [{el, selector}], picked, skipped}: up to 5 picked elements found on the page, leaving out those whose selector is in
   item.shot_selectors. `skipped` counts every picked selector that already has a shot. */
function capResolve(item) {
  var els = capPicked(item), have = (item && item.shot_selectors) || [], out = [], skipped = 0, i, n, sel;
  for (i = 0; i < els.length; i++) {
    sel = String(els[i].selector || '');
    if (have.indexOf(capSelKey(sel)) >= 0) { skipped++; continue; }
    if (out.length >= CAP_MAX_TARGETS) continue;
    try { n = doc.querySelector(sel); } catch (e) { n = null; }
    if (n && !H.isHud(n)) out.push({ el: n, selector: sel });
  }
  return { targets: out, picked: els.length, skipped: skipped };
}
H.capturePlan = capResolve;
// True when every picked element already has a shot: Capture picked has nothing to do.
H.nothingNew = function (plan) { return !!plan && plan.picked > 0 && plan.skipped === plan.picked; };
H.nothingNewText = function (plan) {
  return 'Nothing new to capture: ' + (plan.picked === 1 ? 'the picked element already has a shot' : 'all ' + plan.picked + ' picked elements already have a shot') +
    '. Pick another element, or remove its shot and Save first';
};
H.captureStartText = function (plan, full) {
  return full || !plan || !plan.skipped ? 'Capturing...' : 'Capturing ' + (plan.picked - plan.skipped) + ' new of ' + plan.picked + ' picked...';
};
// Appended to the result: "; skipped 1 already shot".
H.skipNote = function (c) { return c && c.skipped ? '; skipped ' + c.skipped + ' already shot' : ''; };
