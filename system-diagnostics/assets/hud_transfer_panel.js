/* Frontier debug HUD: the drawer's Export panel and Import preview (OBS-057). Nothing is downloaded or saved before the second
   button. A store without `selective_transfer` in /health ignores the choices, so there Export offers only All and Import warns.
   Hoisted into the shared bundle scope; uses hud_transfer.js, hud_projects.js and hud_drawer.js. ES5. */
var PANEL_BTN = '<button type="button" class="fh-btn', transferAsk = 0;

function transferBox(d) { return d && d.querySelector('[data-da=transfer]'); }
function isChoosing() { var t = drawerState.transfer; return !!t && t.kind === 'export' && t.scope === 'chosen'; }
function chosenIds() { return Object.keys((drawerState.transfer && drawerState.transfer.chosen) || {}); }
/* Shows panel *t*, or none; the cards get or lose their checkbox with it. */
function setTransfer(d, t) {
  var before = isChoosing();
  transferAsk++; /* an answer that is still on its way belongs to the panel that was here */
  drawerState.transfer = t;
  drawTransfer(d);
  if (before !== isChoosing()) H.drawerUi.renderList(d, drawerState);
}
function drawTransfer(d) {
  var box = transferBox(d), t = drawerState.transfer, on = doc.activeElement, had, back;
  if (!box) return;
  had = on && box.contains(on) ? on.getAttribute('data-da') : '';
  box.hidden = !t;
  box.innerHTML = !t ? '' : t.kind === 'export' ? exportPanelHtml(t) : importPanelHtml(t);
  back = had && box.querySelector('[data-da=' + had + ']'); /* drawing again must not lose the keyboard focus */
  if (back) back.focus();
}
function panelButtons(go, label, off, cancel, busy) {
  return '<div class="fh-row">' + PANEL_BTN + ' active" data-da="' + go + '"' + (off ? ' disabled style="opacity:.5"' : '') + '>' + H.htmlEsc(label) + '</button>' +
    PANEL_BTN + '" data-da="' + cancel + '"' + (busy ? ' disabled style="opacity:.5"' : '') + '>Cancel</button></div>';
}
function panelNote(text) { return '<div class="fh-muted">' + H.htmlEsc(text) + '</div>'; }

/* ok(modern) once the store has said whether it knows the choices; nothing when another panel opened meanwhile. */
function askStore(d, what, then) {
  var mine = ++transferAsk;
  return H.req(H.baseEndpoint + '/health', 'GET').then(function (res) {
    if (mine !== transferAsk) return null;
    if (!ok(res)) { setStatus(d, failText(res, what)); return null; }
    return then(res.selective_transfer === true);
  }, function () { if (mine === transferAsk) setStatus(d, what + ' failed: network error'); return null; });
}

function openExport(d) {
  if (drawerState.transfer && drawerState.transfer.kind === 'export') return Promise.resolve(null);
  return askStore(d, 'Export', function (modern) {
    setTransfer(d, { kind: 'export', modern: modern, scope: modern && drawerState.project ? 'p:' + drawerState.project : 'all', page: 'all', names: false, chosen: {}, projects: [], pages: [], total: null });
    return countExport(d);
  });
}
/* Asks how many entries the choice has, whatever their status, and which projects and pages there are. */
function countExport(d) {
  var t = drawerState.transfer, asked = t.asked = (t.asked || 0) + 1, name = t.scope.slice(2), q = '';
  if (t.scope !== 'all') q = '&project=' + encodeURIComponent(name) + (name === PAGE_PROJECT ? '&site=' + encodeURIComponent(H.site()) : '');
  if (t.page !== 'all') q += '&page=' + encodeURIComponent(t.page);
  t.total = null;
  drawTransfer(d);
  function gone() { return drawerState.transfer !== t || t.asked !== asked; }
  return H.listObservations('all', t.modern ? 1 : 200, q).then(function (res) {
    if (gone()) return;
    if (!ok(res)) { setTransfer(d, null); setStatus(d, failText(res, 'Export')); return; }
    t.total = totalOf(res);
    t.projects = t.modern && res.projects || [];
    t.pages = t.modern && res.pages || [];
    t.note = t.modern && res.projects_error || '';
    if (t.modern) t.scope = res.project ? 'p:' + res.project : 'all';
    drawTransfer(d);
  }, function () { if (!gone()) { setTransfer(d, null); setStatus(d, 'Export failed: network error'); } });
}
function scopeOptions(t) {
  var all = t.projects.reduce(function (n, p) { return n + p.count; }, 0), h;
  h = optionHtml('all', 'All observations (' + (t.modern ? all : t.total === null ? '...' : t.total) + ')', t.scope === 'all');
  if (!t.modern) return h;
  h += t.projects.map(function (p) { return optionHtml('p:' + p.name, p.name + ' (' + p.count + ')', t.scope === 'p:' + p.name); }).join('');
  return h + optionHtml('chosen', 'Chosen cards (' + chosenIds().length + ')', t.scope === 'chosen');
}
function exportPanelHtml(t) {
  var picking = t.scope === 'chosen', n = picking ? chosenIds().length : t.total, sel = '<select class="fh-select" style="width:auto;min-width:0;flex:1;padding:4px 6px" data-da="';
  var h = '<strong>Export to a file</strong><div class="fh-row">' + sel + 'x-scope" aria-label="What to export">' + scopeOptions(t) + '</select>';
  if (t.modern && !picking) h += sel + 'x-page" aria-label="Page to export">' + H.drawerUi.pageOptions({ pages: t.pages, page: t.page }) + '</select>';
  h += '</div>';
  if (picking) h += panelNote('Tick the cards to export. They stay chosen when you change the filters.');
  if (t.note) h += panelNote(t.note);
  if (t.modern) h += '<label style="display:flex;align-items:center;gap:6px" title="They can identify a client"><input type="checkbox" data-da="x-names"' + (t.names ? ' checked' : '') + '>Include site and project names</label>';
  else h += panelNote('This store is too old to choose a project, a page or cards: the file will have everything.');
  return h + panelButtons('x-go', 'Export ' + (n === null ? '...' : n), !n || t.busy, 'x-cancel', t.busy);
}
function sendExport(d) {
  var t = drawerState.transfer, q = '';
  if (t.scope === 'chosen') q = chosenIds().map(function (id) { return '&id=' + encodeURIComponent(id); }).join('');
  else {
    if (t.scope !== 'all') q = '&project=' + encodeURIComponent(t.scope.slice(2));
    if (t.page !== 'all') q += '&page=' + encodeURIComponent(t.page);
  }
  return sendPanel(d, exportObservations(d, q + (t.names ? '&site=1' : '')));
}
/* The panel waits for the answer: it closes when the store did the work and stays for another try when it did not. */
function sendPanel(d, sent) {
  var t = drawerState.transfer;
  t.busy = true;
  drawTransfer(d);
  return sent.then(function (res) {
    t.busy = false;
    if (drawerState.transfer !== t) return res;
    if (res && !(res.http >= 300)) setTransfer(d, null);
    else drawTransfer(d);
    return res;
  });
}

/* A file was read: show what it would change, or on an older store say that this cannot be shown. */
function previewImport(d, payload) {
  return askStore(d, 'Import', function (modern) {
    var mine = transferAsk;
    if (!modern) { setTransfer(d, { kind: 'import', modern: false, payload: payload, rows: [], off: {} }); return null; }
    return H.req(H.baseEndpoint + '/observations/import?dry_run=1', 'POST', payload).then(function (res) {
      if (mine !== transferAsk) return null;
      if (!ok(res)) { setStatus(d, 'Import failed: ' + (res.message || 'error')); return null; }
      if (!(res.projects || []).length) { setStatus(d, 'The file has no observations'); return null; }
      setTransfer(d, { kind: 'import', modern: true, payload: payload, rows: res.projects, off: {} });
      return res;
    }, function () { if (mine === transferAsk) setStatus(d, 'Import failed: network error'); return null; });
  });
}
function tickedRows(t) { return t.rows.filter(function (r) { return !t.off[r.name]; }).map(function (r) { return r.name; }); }
function importPanelHtml(t) {
  var h = '<strong>Import a file</strong>';
  if (!t.modern) return h + panelNote('This store is too old: there is no preview, and every observation in the file is saved at once.') + panelButtons('i-go', 'Import everything', t.busy, 'i-cancel', t.busy);
  h += panelNote('Nothing is saved yet. Choose the projects to import.') + '<div style="max-height:30vh;overflow-y:auto">' + t.rows.map(function (r) {
    return '<label data-da="i-row" style="display:flex;align-items:center;gap:6px;padding:2px;overflow-wrap:anywhere"><input type="checkbox" data-da="i-project" data-name="' + H.htmlEsc(r.name) + '"' +
      (t.off[r.name] ? '' : ' checked') + (t.busy ? ' disabled' : '') + '><span>' + H.htmlEsc(r.name + ': ' + r.imported + ' new, ' + r.updated + ' updated, ' + r.skipped + ' skipped') + '</span></label>';
  }).join('') + '</div>';
  return h + panelButtons('i-go', 'Import selected', !tickedRows(t).length || t.busy, 'i-cancel', t.busy);
}

/* A select or checkbox of the panel changed. */
function transferChange(d, da, el) {
  var t = drawerState.transfer, was = isChoosing(), go;
  if (!t) return;
  if (da === 'x-names') t.names = el.checked;
  else if (da === 'x-page') { t.page = el.value; countExport(d); }
  else if (da === 'x-scope') {
    t.scope = el.value;
    t.page = 'all'; /* the page may not exist in the other project */
    if (!isChoosing()) countExport(d);
    else { t.asked = (t.asked || 0) + 1; drawTransfer(d); }
    if (was !== isChoosing()) H.drawerUi.renderList(d, drawerState);
  } else if (da === 'i-project') {
    t.off[el.getAttribute('data-name')] = !el.checked;
    go = transferBox(d).querySelector('[data-da=i-go]');
    go.disabled = !tickedRows(t).length;
    go.style.opacity = go.disabled ? '.5' : '';
  }
}
/* True when *act* was a button of the panel or the checkbox of a card. */
function transferAction(d, act, id, btn) {
  var t = drawerState.transfer;
  if (!t || !/^(x-go|x-cancel|i-go|i-cancel|choose)$/.test(act)) return false;
  if (act === 'choose') {
    if (btn.checked) t.chosen[id] = true; else delete t.chosen[id];
    drawTransfer(d);
  } else if (act === 'x-go') sendExport(d);
  else if (act === 'i-go') sendPanel(d, importPayload(d, t.payload, t.modern ? tickedRows(t) : []));
  else setTransfer(d, null);
  return true;
}
H.chooseBoxHtml = function (id) {
  if (!isChoosing()) return '';
  return '<input type="checkbox" data-da="choose" data-id="' + H.htmlEsc(id) + '" aria-label="Export ' + H.htmlEsc(id) + '"' + (drawerState.transfer.chosen[id] ? ' checked' : '') + '> ';
};
var baseDeleteChosen = H.deleteObservation;
H.deleteObservation = function (id) {
  return baseDeleteChosen(id).then(function (res) {
    if (ok(res) && isChoosing() && drawerState.transfer.chosen[id]) { delete drawerState.transfer.chosen[id]; drawTransfer(H.drawerEl); }
    return res;
  });
};
