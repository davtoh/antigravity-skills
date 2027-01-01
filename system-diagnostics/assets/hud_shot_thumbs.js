/* Frontier debug HUD: previews of stored shots (OBS-037). ES5.
   H.capThumbs only knows the shots taken since the page loaded. Drawing an open card (drawer or dialog) asks the store for the
   others, once per shot, and puts each picture into the chip already on screen: drawing the card again would lose what is being typed. */
var thumbAsked = {}; /* 'OBS-001/2' -> a mark for the one request made; removed when the shot is deleted or the store did not answer */
H.thumbHtml = function (n, url) {
  return '<img data-da="shot-thumb" alt="Shot ' + H.htmlEsc(String(n)) + '" src="' + H.htmlEsc(url) + '" style="max-height:32px;max-width:64px;border:1px solid #475569;border-radius:3px">';
};
function thumbShow(id, n, url) {
  var chips = H.panelEl ? H.panelEl.querySelectorAll('[data-da=shot-chip][data-n="' + n + '"]') : [], i, owner, tier;
  for (i = 0; i < chips.length; i++) {
    owner = chips[i].querySelector('[data-id]'); /* the x or Undo button names the observation */
    tier = chips[i].querySelector('[data-da=shot-tier]');
    if (owner && owner.getAttribute('data-id') === id && tier && !chips[i].querySelector('[data-da=shot-thumb]')) tier.insertAdjacentHTML('afterend', H.thumbHtml(n, url));
  }
}
function thumbLoad(id, n) {
  var key = id + '/' + n, mark = {};
  if (thumbAsked[key]) return;
  thumbAsked[key] = mark;
  H.req(H.baseEndpoint + '/observations/' + encodeURIComponent(id) + '/screenshot/' + encodeURIComponent(String(n)), 'GET').then(function (r) {
    if (thumbAsked[key] !== mark) return; /* deleted meanwhile */
    if (r.http !== 200) { if (r.http !== 404) delete thumbAsked[key]; return; } /* 404: no such file, asking again will not help */
    if (!/^image\/(png|jpeg|jpg|webp|gif)$/.test(r.type) || !r.data) return;
    var mine = H.capThumbs[id] = H.capThumbs[id] || {};
    if (!mine[n]) mine[n] = 'data:' + r.type + ';base64,' + r.data;
    thumbShow(id, n, mine[n]);
  }).then(null, function () { if (thumbAsked[key] === mark) delete thumbAsked[key]; }); /* store unreachable: the next draw asks again */
}
var thumbBaseShots = H.drawerUi.renderShots;
H.drawerUi.renderShots = function (it, open) {
  var shots = open && it && Array.isArray(it.screenshots) ? it.screenshots : [], have = (it && H.capThumbs[it.id]) || {};
  shots.forEach(function (s) { if (s.path && !have[s.n]) thumbLoad(it.id, s.n); });
  return thumbBaseShots(it, open);
};
var thumbBaseDelete = H.deleteShot;
H.deleteShot = function (id, n) {
  return thumbBaseDelete(id, n).then(function (r) {
    if (r && r.http === 200) delete thumbAsked[id + '/' + n]; /* the store may give this number to a later shot */
    return r;
  });
};
