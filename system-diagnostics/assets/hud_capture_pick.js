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
/* OBS-042: a hover overlay loses the class its selector was built from, turns invisible or leaves the page once the mouse moves to the
   HUD. So a pick is remembered with the elements around it until the page changes, and an invisible one is shot as its container. */
var CAP_LIVE_MAX = 40, capLive = [];
function capUp(el) {
  var up = [];
  while (el && up.length < 12) { el = el.parentNode || el.host; if (el && el.nodeType === 1) up.push(el); }
  return up;
}
H.rememberPick = function (pick) {
  capLive = capLive.filter(function (p) { return p.selector !== pick.selector; });
  capLive.push({ selector: pick.selector, el: pick.element, up: capUp(pick.element), url: win.location.href });
  if (capLive.length > CAP_LIVE_MAX) capLive.shift();
};
function capShown(el) {
  var r = el.getBoundingClientRect();
  return r.width > 0 && r.height > 0 && (!el.checkVisibility || el.checkVisibility({ opacityProperty: true, visibilityProperty: true, checkOpacity: true, checkVisibilityCSS: true }));
}
// The nearest visible ancestor of about the picked size. A larger one (the whole page behind a closed dialog) is not what was picked.
function capContainer(up, rect) {
  var i, r;
  if (!rect || !(rect.w > 0) || !(rect.h > 0)) return null;
  for (i = 0; i < up.length; i++) {
    if (up[i].isConnected === false) continue;
    r = up[i].getBoundingClientRect();
    if (r.width > rect.w * 1.5 || r.height > rect.h * 1.5) return null;
    if (r.width >= rect.w * 0.5 && r.height >= rect.h * 0.5 && capShown(up[i])) return up[i];
  }
  return null;
}
// {el, container}: the picked element, or its container when the element itself cannot be seen now. Null when neither is on the page.
function capFind(sel, rect) {
  var el = H.resolve(sel), live = capLive.filter(function (p) { return p.selector === sel && p.url === win.location.href; })[0], box;
  if (!el && live && live.el.isConnected) el = live.el;
  if (el && capShown(el)) return { el: el, container: false };
  box = capContainer(el ? capUp(el) : (live ? live.up : []), rect);
  return box ? { el: box, container: true } : (el ? { el: el, container: false } : null);
}
/* {targets: [{el, selector, container}], picked, skipped, missing}: up to 5 picked elements found on the page, leaving out those whose
   selector is in item.shot_selectors. `skipped` counts picks that already have a shot, `missing` those not on the page now. */
function capResolve(item) {
  var els = capPicked(item), have = (item && item.shot_selectors) || [], out = [], skipped = 0, missing = 0, i, found, sel;
  for (i = 0; i < els.length; i++) {
    sel = String(els[i].selector || '');
    if (have.indexOf(capSelKey(sel)) >= 0) { skipped++; continue; }
    if (out.length >= CAP_MAX_TARGETS) continue;
    found = capFind(sel, els[i].rect);
    if (!found) missing++;
    else if (!H.isHud(found.el)) out.push({ el: found.el, selector: sel, container: found.container });
  }
  return { targets: out, picked: els.length, skipped: skipped, missing: missing };
}
H.missingText = function (item) {
  var path = item && item.page_path;
  if (item && H.otherSite(item.site)) return 'Picked element not found on this page (navigate to ' + item.site + (path || '') + ')';
  return 'Picked element not found on this page (' + (path && path === H.pagePath() ? 'it may only show while hovered or open: pick what is behind it' : 'navigate to ' + (path || 'its page')) + ')';
};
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
// Appended to the result: "; skipped 1 already shot; 1 not on the page now; 1 hidden now, shot its container".
H.skipNote = function (c) {
  if (!c) return '';
  return (c.skipped ? '; skipped ' + c.skipped + ' already shot' : '') + (c.missing ? '; ' + c.missing + ' not on the page now' : '') +
    (c.containers ? '; ' + c.containers + ' hidden now, shot its container' : '');
};
