/* Frontier debug HUD: the compact "Attach" menu (OBS-008). Uses `H`, `win`, `doc` from hud_core.js; loads after hud_capture.js.
   The expanded drawer card and the Debug Observation dialog both get one <details> menu instead of loose capture buttons.
   Dialog, editing (Open): captures upload straight to H.editingId. Dialog, new: shots queue in H.pendingShots and upload after Log creates the id. */
H.pendingShots = []; H.attGen = 0;
var ATT_CSS = '.fh-menu{position:relative;display:inline-block;}.fh-menu>summary{list-style:none;}.fh-menu>summary::-webkit-details-marker{display:none;}' +
  '.fh-menu-list{position:absolute;z-index:2;left:0;top:100%;margin-top:2px;background:#111827;border:1px solid #f59e0b;border-radius:6px;padding:4px;display:flex;flex-direction:column;gap:4px;min-width:140px;}' +
  '.fh-card .fh-menu-list{top:auto;bottom:100%;margin:0 0 2px 0;}.fh-menu-list .fh-btn{text-align:left;}';

// attr is 'da' (drawer card) or 'a' (dialog); items are [action, label, title].
H.attachMenuHtml = function (attr, id, items) {
  var h = '<details class="fh-menu" data-attach-menu="' + attr + '"><summary class="fh-btn" title="Attach: pick an element or capture a screenshot">Attach &#9662;</summary><div class="fh-menu-list">', i;
  for (i = 0; i < items.length; i++) {
    h += '<button type="button" class="fh-btn" data-' + attr + '="' + items[i][0] + '"' + (id ? ' data-id="' + H.htmlEsc(id) + '"' : '') + ' title="' + H.htmlEsc(items[i][2]) + '">' + H.htmlEsc(items[i][1]) + '</button>';
  }
  return h + '</div></details>';
};
H.cardAttachMenu = function (id) {
  return H.attachMenuHtml('da', id, [
    ['attach-pick', H.activePicks().length ? 'Attach Pick' : 'Pick element', 'Attach the element you picked, or pick one now'],
    ['capture', 'Capture picked', 'Screenshot the elements attached to ' + id],
    ['capture-full', 'Full page', 'Screenshot the whole visible page']]);
};
H.dialogAttachMenu = function () {
  return H.attachMenuHtml('a', null, [
    ['att-cap', 'Capture picked', 'Screenshot the elements picked in this dialog'],
    ['att-full', 'Full page', 'Screenshot the whole visible page']]);
};

function attSay(text, isErr) { if (H.updateUi) H.updateUi(text, isErr); }
function attTiers(results) { return results.map(function (r) { return r.tier; }).join(','); }
// Dialog capture: upload to the observation being edited, or queue until Log creates one. Resolves the status text.
H.dialogCapture = function (full) {
  var editId = H.editingId, gen = H.attGen, item = { id: editId, elements: H.activePicks() }, text;
  attSay('Capturing...');
  return H.captureShots(item, full).then(function (c) {
    if (!c.results.length) { attSay(c.message, true); return c.message; }
    // A Log, Open or Cancel while capturing moved the dialog on: never let these shots land on another observation.
    if (gen !== H.attGen || editId !== H.editingId) { text = 'Discarded capture: the dialog changed while capturing, capture again'; attSay(text, true); return text; }
    if (!editId) {
      H.pendingShots = H.pendingShots.concat(c.results).slice(-10); H.renderPendingShots();
      text = 'Captured ' + c.results.length + ' (tier ' + attTiers(c.results) + '): uploads when you Log';
      attSay(text); return text;
    }
    return H.uploadShots(editId, c.results).then(function (r) {
      var good = r && r.http === 201;
      text = good ? 'Captured ' + r.count + ' for ' + editId + ' (tier ' + r.tier + ')' : 'Capture failed (' + ((r && r.http) || '?') + '): ' + ((r && r.message) || 'error');
      attSay(text, !good);
      if (good && H.refreshCounts) H.refreshCounts();
      H.refreshSavedShots();
      return text;
    });
  });
};
H.pendingShotChips = function () {
  var h = '', i, s;
  for (i = 0; i < H.pendingShots.length; i++) {
    s = H.pendingShots[i];
    h += '<span class="fh-chip" data-a="pending-shot" title="Uploads when you Log"><span class="fh-chip" style="padding:0 4px;flex-shrink:0">T' + H.htmlEsc(String(s.tier)) + '</span>' +
      (s.png ? '<img alt="Pending shot" src="' + H.htmlEsc(s.png) + '" style="max-height:32px;max-width:64px;border:1px solid #475569;border-radius:3px">' : '') +
      '<span class="fh-chip-label">Shot (pending)</span><button type="button" class="fh-btn" style="padding:0 4px;flex-shrink:0" data-a="att-drop" data-idx="' + i + '">x</button></span>';
  }
  return h;
};

// After Log creates an observation, upload the queued shots to its new id.
var attBaseLog = H.logObservation;
H.logObservation = function (kind, message) {
  var creating = !H.editingId, n = H.pendingShots.length, bare = !String(message || '').replace(/\s+/g, '');
  if (creating && n && bare && !H.activePicks().length && !(H.allPendingTraces && H.allPendingTraces().length)) message = '[shots] ' + n + ' screenshot' + (n === 1 ? '' : 's');
  return attBaseLog(kind, message).then(function (res) {
    var shots = H.pendingShots, id = res && res.id, ok = res && res.http >= 200 && res.http < 300;
    if (ok) { H.attGen++; H.renderSavedShots(); }
    if (!creating || !shots.length || !id || !ok) return res;
    H.pendingShots = []; H.renderPendingShots();
    return H.uploadShots(id, shots).then(function (r) {
      var good = r && r.http === 201;
      attSay(good ? 'Saved ' + id + ' with ' + r.count + ' shot' + (r.count === 1 ? '' : 's') : 'Saved ' + id + ', shot upload failed (' + ((r && r.http) || '?') + '): ' + ((r && r.message) || 'error'), !good);
      if (H.refreshCounts) H.refreshCounts();
      return res;
    });
  });
};
// Shots queued for a new card are parked with it by hud_parking.js, which wraps this.
var attBaseOpen = H.openInComposer;
H.openInComposer = function (entry) {
  attBaseOpen(entry);
  if (!entry || !entry.id) return;
  H.attGen++;
  H.savedShots = { id: entry.id, screenshots: Array.isArray(entry.screenshots) ? entry.screenshots : [] }; H.renderSavedShots();
};

// OBS-010: screenshots already stored on the observation being edited, drawn with the drawer's chips (tier badge, thumbnail, x).
H.savedShots = null;
H.renderSavedShots = function () {
  var box = H.panelEl && H.panelEl.querySelector && H.panelEl.querySelector('[data-a=saved-shots]'), s = H.savedShots;
  if (box) box.innerHTML = (s && s.id === H.editingId) ? H.drawerUi.renderShots(s, true) : '';
};
// Re-read the list from the store (after a capture, a delete or a reload); a failed read keeps what is shown.
H.refreshSavedShots = function () {
  var id = H.editingId;
  H.renderSavedShots();
  if (!id) return Promise.resolve(null);
  return H.getObservation(id).then(function (res) {
    if (!res || res.http !== 200 || res.id !== id || H.editingId !== id) return null;
    H.savedShots = { id: id, screenshots: Array.isArray(res.screenshots) ? res.screenshots : [] }; H.renderSavedShots();
    return H.savedShots;
  }, function () { return null; });
};

// Pending shots get their own chip row, redrawn only when the queue changes (updateUi runs on every recorded event).
H.renderPendingShots = function () {
  var box = H.panelEl && H.panelEl.querySelector && H.panelEl.querySelector('[data-a=pending-shots]');
  if (box) box.innerHTML = H.pendingShotChips();
};
var attBaseCancel = H.cancelEdit;
H.cancelEdit = function () { H.attGen++; attBaseCancel(); H.renderSavedShots(); };
function attWire(p) {
  var style = doc.createElement('style'), pick = p.querySelector && p.querySelector('[data-a=pick]'), chips = p.querySelector && p.querySelector('[data-a=chips]');
  style.textContent = H.scopeCss(ATT_CSS);
  if (p.appendChild) p.appendChild(style);
  if (pick && pick.insertAdjacentHTML) pick.insertAdjacentHTML('afterend', H.dialogAttachMenu());
  if (chips && chips.insertAdjacentHTML) chips.insertAdjacentHTML('afterend', '<div data-a="saved-shots"></div><div class="fh-chips" data-a="pending-shots"></div>');
  p.addEventListener('click', function (e) {
    var t = e.target, btn = t && t.closest ? t.closest('[data-a],[data-da]') : null, menu;
    if (!btn || !btn.getAttribute) return;
    menu = btn.closest ? btn.closest('details.fh-menu') : null;
    if (menu && btn.tagName !== 'SUMMARY') menu.open = false;
    var a = btn.getAttribute('data-a');
    if (a === 'att-cap' || a === 'att-full') H.dialogCapture(a === 'att-full');
    else if (a === 'att-drop') { H.pendingShots.splice(parseInt(btn.getAttribute('data-idx'), 10), 1); H.renderPendingShots(); attSay('Removed pending shot'); }
    // The drawer sits inside the panel and handles its own x, so only take clicks from the dialog's row.
    else if (btn.getAttribute('data-da') === 'remove-shot' && btn.closest('[data-a="saved-shots"]')) {
      H.removeShotAction(btn.getAttribute('data-id'), btn.getAttribute('data-n'), function (text, good) { attSay(text, !good); if (good) H.refreshSavedShots(); });
    }
  });
}
var attBaseBuild = H.buildPanel;
H.buildPanel = function () { var p = attBaseBuild(); attWire(p); return p; };
