/* Frontier debug HUD: the shot viewer (OBS-049). ES5.
   A click on a shot's preview or label opens the picture large, above the drawer and the dialog, with Copy path, Copy image and
   Open in new tab, plus Show in folder and Open in default app when the store says it may start programs.
   It lives inside H.panelEl, so shots leave it out. While it is open it takes every key: the page and Pick see none. */
var sv = null; /* while open: {el, id, shots, at, first, card, mayOpen, got: {n: {url, blob, file}}} */
var svSpent = ''; /* the key that closed it: its keyup must not reach the page either */
function svPart(name) { return sv.el.querySelector('[data-v=' + name + ']'); }
function svShot() { return sv.shots[sv.at]; }
function svSay(text) { svPart('say').textContent = text; }
function svTell(text) { if (H.updateUi) H.updateUi(text, true); setStatus(H.drawerEl, text); }
function svMarkup() {
  function btn(name, label, title) { return '<button type="button" class="fh-btn" data-v="' + name + '" title="' + title + '">' + label + '</button>'; }
  return '<div class="fh-row"><strong data-v="title"></strong><div class="fh-bar">' + btn('prev', 'Previous', 'Previous shot (left arrow)') + btn('next', 'Next', 'Next shot (right arrow)') +
    btn('path', 'Copy path', 'Copy the full path of the image file') + btn('image', 'Copy image', 'Copy the picture, to paste it somewhere else') +
    btn('tab', 'Open in new tab', 'Open the picture alone in a new tab') + btn('folder', 'Show in folder', 'Show the image file in its folder, on the computer that runs the store') +
    btn('app', 'Open in default app', 'Open the image file in its default app, on the computer that runs the store') + btn('close', 'x', 'Close (Esc)') + '</div></div>' +
    '<div class="fh-view-stage" data-v="stage"><img data-v="img"></div><div class="fh-status" data-v="say" role="status"></div>';
}
function svCanCopyImage(shot) {
  var clip = win.navigator && win.navigator.clipboard; /* only on secure pages; browsers take PNG only */
  return !!(clip && clip.write && win.ClipboardItem && /\.png$/i.test(shot.path));
}
function svOff(name, off) { svPart(name).setAttribute('aria-disabled', off ? 'true' : 'false'); }
function svHide(name, hide) {
  if (hide && doc.activeElement === svPart(name)) svPart('close').focus();
  svPart(name).hidden = hide;
}
function svDraw() {
  var s = svShot(), got = sv.got[s.n], url = got ? got.url : (H.capThumbs[sv.id] || {})[s.n], img = svPart('img'), name = 'Shot ' + s.n + ' of ' + sv.id;
  svPart('title').textContent = name + ' (' + (sv.at + 1) + ' of ' + sv.shots.length + ')';
  sv.el.setAttribute('aria-label', name);
  img.alt = name; img.hidden = !url;
  if (url) img.src = url; else img.removeAttribute('src');
  svOff('prev', sv.at === 0); svOff('next', sv.at === sv.shots.length - 1);
  ['path', 'image', 'tab', 'folder', 'app'].forEach(function (k) { svOff(k, !got); });
  svHide('image', !svCanCopyImage(s)); svHide('folder', !sv.mayOpen); svHide('app', !sv.mayOpen);
  svSay(got ? '' : 'Loading...');
}
function svBlob(type, data) {
  var raw = win.atob(data), bytes = new Uint8Array(raw.length), i;
  for (i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
  return new win.Blob([bytes], { type: type });
}
function svLoad() {
  var mine = sv, s = svShot();
  function current() { return sv === mine && svShot() === s; }
  if (mine.got[s.n]) return;
  H.req(H.baseEndpoint + '/observations/' + encodeURIComponent(mine.id) + '/screenshot/' + encodeURIComponent(String(s.n)), 'GET').then(function (r) {
    if (!current()) return;
    if (r.http === 404) { svClose(); svTell('Shot ' + s.n + ' of ' + mine.id + ' has no picture in the store any more'); return; }
    if (r.http !== 200) { svSay('Loading failed (' + r.http + '): ' + (r.message || 'error')); return; }
    if (!/^image\/(png|jpeg|jpg|webp|gif)$/.test(r.type) || !r.data) { svSay('Loading failed: the store did not send a picture'); return; }
    mine.got[s.n] = { url: 'data:' + r.type + ';base64,' + r.data, blob: svBlob(r.type, r.data), file: r.file };
    mine.mayOpen = r.open === true;
    svDraw();
  }).then(null, function (e) { if (current()) svSay('Loading failed: ' + ((e && e.message) || 'no answer from the store')); });
}
function svShow(at) {
  if (at < 0 || at >= sv.shots.length) return;
  sv.at = at; svDraw(); svLoad();
}
function svOpen(id, shots, n, card) {
  var at = -1, el = doc.createElement('div');
  shots = shots.filter(function (s) { return s.path; });
  shots.forEach(function (s, i) { if (String(s.n) === String(n)) at = i; });
  if (at < 0) return;
  if (sv) svClose();
  el.className = 'fh-view'; el.setAttribute('role', 'dialog'); el.setAttribute('aria-modal', 'true');
  el.innerHTML = svMarkup();
  el.addEventListener('click', svClick);
  H.panelEl.appendChild(el);
  sv = { el: el, id: id, shots: shots, at: at, first: n, card: card, got: {} };
  svShow(at);
  svPart('close').focus();
}
/* The card or the dialog row may have been drawn again meanwhile, so find the pill by its number. */
function svClose() {
  var v = sv, pill;
  if (!v) return;
  sv = null;
  if (v.el.parentNode) v.el.parentNode.removeChild(v.el);
  pill = H.panelEl.querySelector((v.card ? '[data-obs-id="' + v.id + '"]' : '[data-a=saved-shots]') + ' [data-da=shot-chip][data-n="' + v.first + '"] [data-da=shot-open]');
  if (pill) pill.focus({ preventScroll: true });
}
function svCopied(done, failed) {
  var mine = sv, back = doc.activeElement;
  return function (ok) {
    if (sv !== mine) return;
    svSay(ok === true ? done : failed(ok));
    if (back && !mine.el.contains(doc.activeElement)) back.focus(); /* the fallback copy selects a field outside */
  };
}
function svCopyImage(blob) {
  var said = svCopied('Copied the image', function (e) { return 'Copy failed: ' + ((e && e.message) || 'the browser refused'); });
  try { win.navigator.clipboard.write([new win.ClipboardItem({ 'image/png': blob })]).then(function () { said(true); }, said); } catch (e) { said(e); }
}
/* A blob: address, because browsers refuse to open data: pages. It is released once the tab has had time to read it. */
function svNewTab(blob) {
  var url = win.URL.createObjectURL(blob), tab = null;
  try { tab = win.open(url, '_blank'); } catch (e) { tab = null; }
  if (tab) { try { tab.opener = null; } catch (e) { /* the picture has no script anyway */ } }
  win.setTimeout(function () { win.URL.revokeObjectURL(url); }, tab ? 60000 : 0);
  svSay(tab ? 'Opened in a new tab' : 'The browser blocked the new tab: allow pop-ups for this page');
}
/* The store starts the program: it gets only the shot's address and 'folder' or 'app', never a path. */
function svOpenOutside(where) {
  var mine = sv, s = svShot();
  function say(text) { if (sv === mine && svShot() === s) svSay(text); }
  say('Opening...');
  H.req(H.baseEndpoint + '/observations/' + encodeURIComponent(mine.id) + '/screenshot/' + encodeURIComponent(String(s.n)) + '/open', 'POST', { 'in': where }).then(function (r) {
    if (r.http !== 200) say('Opening failed (' + r.http + '): ' + (r.message || 'error'));
    else say(where === 'folder' ? 'Shown in its folder' : 'Opened in the default app');
  }).then(null, function (e) { say('Opening failed: ' + ((e && e.message) || 'no answer from the store')); });
}
function svAct(name) {
  var got = sv.got[svShot().n];
  if (name === 'close') svClose();
  else if (name === 'prev') svShow(sv.at - 1);
  else if (name === 'next') svShow(sv.at + 1);
  else if (!got) return;
  else if (name === 'image') svCopyImage(got.blob);
  else if (name === 'tab') svNewTab(got.blob);
  else if (name === 'folder' || name === 'app') svOpenOutside(name);
  else if (!got.file) svSay('The store did not send the file path: update the sidecar');
  else H.copyText(got.file).then(svCopied('Copied ' + got.file, function () { return 'Copy failed, select it here: ' + got.file; }));
}
function svClick(e) {
  var btn = e.target.closest('button'), part = e.target.getAttribute('data-v');
  if (btn) svAct(btn.getAttribute('data-v'));
  else if (part === 'stage' || e.target === sv.el) svClose();
}
function svTab(e) {
  var list = Array.prototype.filter.call(sv.el.querySelectorAll('button'), function (b) { return !b.hidden; });
  var at = list.indexOf(doc.activeElement), to = at < 0 ? 0 : (at + (e.shiftKey ? list.length - 1 : 1)) % list.length;
  e.preventDefault();
  list[to].focus();
}
function svKey(e) {
  if (!sv) return;
  if (!sv.el.getClientRects().length) { svClose(); return; } /* the HUD was hidden or removed under it */
  e.stopImmediatePropagation();
  if (e.key === 'Escape') { e.preventDefault(); svSpent = e.key; svClose(); }
  else if (e.key === 'Tab') svTab(e);
  else if (/^Arrow(Left|Right)$/.test(e.key) && !e.altKey && !e.ctrlKey && !e.metaKey) { e.preventDefault(); svShow(sv.at + (e.key === 'ArrowLeft' ? -1 : 1)); }
  else if (e.repeat && e.key === 'Enter') e.preventDefault(); /* still held from opening it: would press x */
}
function svKeyUp(e) {
  if (sv || (svSpent && e.key === svSpent)) e.stopImmediatePropagation();
  svSpent = '';
}
// Registered at load, before Pick or a menu can add theirs, so the viewer gets a key first.
if (win.addEventListener) { win.addEventListener('keydown', svKey, true); win.addEventListener('keyup', svKeyUp, true); }

function svFromPill(e) {
  var t = e.target && e.target.closest ? e.target.closest('[data-da=shot-open],[data-da=shot-thumb]') : null, chip, card, id, it;
  if (!t || !t.getAttribute || !/^shot-(open|thumb)$/.test(t.getAttribute('data-da') || '')) return false;
  chip = t.closest('[data-da=shot-chip]'); card = t.closest('[data-obs-id]');
  id = card && card.getAttribute('data-obs-id'); it = card ? findItem(id) : H.savedShots;
  if (chip && it) svOpen(it.id, it.screenshots || [], chip.getAttribute('data-n'), !!card);
  return true;
}
var svBaseBuild = H.buildPanel;
H.buildPanel = function () {
  var p = svBaseBuild();
  p.addEventListener('click', svFromPill);
  p.addEventListener('keydown', function (e) { if ((e.key === 'Enter' || e.key === ' ') && svFromPill(e)) e.preventDefault(); });
  return p;
};
// A shot deleted under the viewer: close it, or take that shot out of the walk.
function svDrop(id, n) {
  var now;
  if (!sv || sv.id !== id) return;
  now = svShot();
  if (n === undefined || String(now.n) === String(n)) { svClose(); svTell((n === undefined ? id : 'Shot ' + n + ' of ' + id) + ' was deleted'); return; }
  sv.shots = sv.shots.filter(function (s) { return String(s.n) !== String(n); });
  sv.at = sv.shots.indexOf(now);
  svDraw();
}
var svBaseDelete = H.deleteShot, svBaseDeleteObs = H.deleteObservation;
H.deleteShot = function (id, n) { return svBaseDelete(id, n).then(function (r) { if (r && r.http === 200) svDrop(id, n); return r; }); };
H.deleteObservation = function (id) { return svBaseDeleteObs(id).then(function (r) { if (r && r.http === 200) svDrop(id); return r; }); };
