/* Frontier debug HUD: the drawer's filters by project, page and text (OBS-055, OBS-056). The store applies them, so an entry
   outside the 50 loaded is found. A store that sends no `projects` ignores them: the project row stays hidden and the drawer
   filters what it loaded. Hoisted into the shared bundle scope; uses drawerState and helpers from hud_drawer.js. ES5. */
var PAGE_PROJECT = '@site', SEARCH_WAIT_MS = 250, SEARCHING = 'Searching...', MAX_HOST = 24, searchTimer = null;

H.projectRowHtml = function () {
  return '<div class="fh-row" data-da="project-row" hidden><select class="fh-select" data-da="project" title="Filter by project" style="width:auto;min-width:0;flex:1;padding:4px 6px"></select>' +
    '<button type="button" class="fh-btn" data-da="project-all" title="Show the observations of every project">All</button></div>';
};
function optionHtml(value, label, chosen) {
  return '<option value="' + H.htmlEsc(value) + '"' + (chosen ? ' selected' : '') + '>' + H.htmlEsc(label) + '</option>';
}
function renderProjects(d, state) {
  var row = d.querySelector('[data-da=project-row]'), sel = d.querySelector('[data-da=project]'), all = d.querySelector('[data-da=project-all]'), known = false, h;
  if (!row || !sel || !all) return;
  row.hidden = !state.byStore;
  if (!state.byStore) return;
  h = state.projects.map(function (p) {
    if (p.name === state.project) known = true;
    return optionHtml(p.name, p.name + ' (' + p.count + ')', p.name === state.project);
  }).join('');
  if (state.project && !known) h += optionHtml(state.project, state.project + ' (0)', true);
  sel.innerHTML = optionHtml('', 'All projects', !state.project) + h;
  all.className = state.project ? 'fh-btn' : 'fh-btn active';
  all.setAttribute('aria-pressed', state.project ? 'false' : 'true');
}

function trimmedQuery() { return String(drawerState.query || '').replace(/^\s+|\s+$/g, ''); }
function pageChosen() { return !!drawerState.page && drawerState.page !== 'all'; }
/* The filters as the end of a list URL. */
function listFilters() {
  var s = drawerState, out = s.project ? '&project=' + encodeURIComponent(s.project) : '';
  if (s.project === PAGE_PROJECT) out += '&site=' + encodeURIComponent(H.site());
  if (pageChosen()) out += '&page=' + encodeURIComponent(s.page);
  return trimmedQuery() ? out + '&q=' + encodeURIComponent(trimmedQuery()) : out;
}
/* Every list request takes a number; an answer whose number is not the last one is dropped. */
function newListRequest() {
  if (searchTimer) win.clearTimeout(searchTimer);
  searchTimer = null;
  drawerState.asked = (drawerState.asked || 0) + 1;
  return drawerState.asked;
}
function takeAnswer(res) {
  var s = drawerState, total = totalOf(res);
  s.items = Array.isArray(res.observations) ? res.observations : [];
  s.byStore = Array.isArray(res.projects);
  s.projects = s.byStore ? res.projects : [];
  s.pages = s.byStore && Array.isArray(res.pages) ? res.pages : null;
  if (s.byStore) s.project = String(res.project || '');
  s.partial = s.byStore || total === s.items.length ? '' : ' (searched only the ' + s.items.length + ' loaded of ' + total + ' ' + s.filter + ')';
}
/* The badge counts every active entry, whatever the filters: the project counts are taken before them. */
function countActive(res) {
  if (drawerState.filter !== 'active') { H.refreshCounts(); return; }
  H.drawerUi.updateCounts(drawerState.byStore ? drawerState.projects.reduce(function (n, p) { return n + p.count; }, 0) : totalOf(res));
}
function listStatus(res) {
  var s = drawerState, n = s.items.length, total = totalOf(res), narrowed = s.byStore && (pageChosen() || trimmedQuery());
  return (typeof total === 'number' && total !== n ? n + ' of ' : '') + total + (narrowed ? ' matching' + (s.filter === 'all' ? '' : ', ' + s.filter) : ' ' + s.filter) +
    (s.byStore && s.project ? ' in ' + s.project : '') + (res.projects_error ? '. ' + res.projects_error : '');
}

function chooseProject(name) {
  drawerState.project = name;
  drawerState.page = 'all'; /* the page may not exist in the other project */
  H.refreshDrawer();
}
function choosePage(d, page) {
  drawerState.page = page || 'all';
  if (drawerState.byStore) H.refreshDrawer();
  else H.drawerUi.renderList(d, drawerState);
}
/* What is loaded is filtered at once; the store is asked after the last key. */
function searchFor(d, text) {
  drawerState.query = text;
  if (drawerState.byStore !== false) {
    newListRequest();
    searchTimer = win.setTimeout(function () { H.refreshDrawer(); }, SEARCH_WAIT_MS);
    setStatus(d, SEARCHING);
  }
  H.drawerUi.renderList(d, drawerState);
}
function isSearching(d) {
  var st = d.querySelector('[data-a=dstatus]');
  return !!st && st.textContent === SEARCHING;
}

/* Go to a linked entry: as it is when the list shows it, else without filters, and by its ID when it is not among the loaded. */
function jumpTo(d, id) {
  var local = findItem(id), fEl = d.querySelector('[data-da=filter]');
  drawerState.selectedId = id;
  if (!local || !drawerState.byStore) resetView(d);
  if (local) { H.drawerUi.renderList(d, drawerState); H.drawerUi.focusCard(d, id); return; }
  drawerState.filter = 'all';
  if (fEl) fEl.value = 'all';
  H.refreshDrawer().then(function (items) {
    if (!items || H.drawerUi.focusCard(d, id) || !drawerState.byStore) return null;
    var sEl = d.querySelector('[data-da=search]');
    drawerState.query = id;
    if (sEl) sEl.value = id;
    return H.refreshDrawer().then(function (found) {
      if (found && !H.drawerUi.focusCard(d, id)) setStatus(d, id + ' is not in this store');
    });
  });
}

/* Where a card was logged: the path, with the host only when the list has more than one site. */
function hasManySites(items) {
  var first = '';
  return items.some(function (it) { if (!it.site || it.site === first) return false; if (first) return true; first = it.site; return false; });
}
function shortHost(site) {
  var host = String(site || '').replace(/^https?:\/\/(www\.)?/, '');
  return host.length > MAX_HOST ? host.slice(0, MAX_HOST - 1) + '\u2026' : host;
}
H.placeHtml = function (it, manySites) {
  var path = it.page_path || '/', tip = (it.site || '') + path + (it.project ? '\nProject: ' + it.project : '');
  return '<span class="fh-muted" data-da="place" title="' + H.htmlEsc(tip) + '">' + H.htmlEsc((manySites ? shortHost(it.site) : '') + path) + '</span>';
};
