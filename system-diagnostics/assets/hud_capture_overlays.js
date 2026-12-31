/* Frontier debug HUD: detect visible overlapping sibling/positioned overlays on picked elements (OBS-169).
   Shared bundle scope, used by hud_capture.js; ES5. */
var CAP_NON_RENDERED = /^(SCRIPT|STYLE|TEMPLATE|NOSCRIPT|META|LINK|TITLE|HEAD)$/;
var CAP_OVERLAY_VISIT_LIMIT = 200;

function capRectsHit(a, b) {
  return a.width > 0 && a.height > 0 && b.width > 0 && b.height > 0 &&
    a.left < b.right - 0.5 && a.right > b.left + 0.5 &&
    a.top < b.bottom - 0.5 && a.bottom > b.top + 0.5;
}
function capIsHudOrBox(el) {
  return !el || el === H.panelEl || el.id === '__frontier_hud_box__' || (H.isHud && H.isHud(el));
}
function capOverlayVisible(el, cs) {
  if (!el || el.nodeType !== 1 || el.hidden || CAP_NON_RENDERED.test(el.tagName)) return false;
  if (capIsHudOrBox(el)) return false;
  cs = cs || win.getComputedStyle(el);
  if (cs.display === 'none' || cs.visibility === 'hidden' || cs.visibility === 'collapse') return false;
  if (parseFloat(cs.opacity) === 0) return false;
  if (el.checkVisibility && !el.checkVisibility({ opacityProperty: true, visibilityProperty: true, checkOpacity: true, checkVisibilityCSS: true })) return false;
  return true;
}
function capPaintLayer(cs) {
  var z = cs.zIndex, zi = z && z !== 'auto' ? parseInt(z, 10) : NaN;
  if (!isNaN(zi)) return zi < 0 ? [-1, zi] : (zi > 0 ? [2, zi] : [1, 0]);
  if (cs.position !== 'static' || cs.transform !== 'none' || parseFloat(cs.opacity) < 1) return [1, 0];
  return [0, 0];
}
function capPaintsAbove(sibCs, sibIdx, curCs, curIdx) {
  var sl = capPaintLayer(sibCs), cl = capPaintLayer(curCs);
  if (sl[0] !== cl[0]) return sl[0] > cl[0];
  if (sl[1] !== cl[1]) return sl[1] > cl[1];
  return sibIdx > curIdx;
}
function capHasVisibleBorder(cs) {
  var sides = ['Top', 'Right', 'Bottom', 'Left'], i, w, s, c;
  for (i = 0; i < sides.length; i++) {
    w = parseFloat(cs['border' + sides[i] + 'Width']) || 0;
    s = cs['border' + sides[i] + 'Style'];
    c = cs['border' + sides[i] + 'Color'];
    if (w > 0 && s && s !== 'none' && c !== 'rgba(0, 0, 0, 0)' && c !== 'transparent') return true;
  }
  return false;
}
function capHasOwnPaint(el, cs) {
  var i, ch;
  if (CAP_MEDIA.test(el.tagName) || el.localName === 'svg') return true;
  if (cs.backgroundColor !== 'rgba(0, 0, 0, 0)' && cs.backgroundColor !== 'transparent') return true;
  if (cs.backgroundImage !== 'none' || cs.boxShadow !== 'none') return true;
  if (cs.backdropFilter && cs.backdropFilter !== 'none') return true;
  if (capHasVisibleBorder(cs)) return true;
  for (i = 0; i < el.childNodes.length; i++) {
    ch = el.childNodes[i];
    if (ch.nodeType === 3 && /\S/.test(ch.data || '')) return true;
  }
  return false;
}
function capHasOverlayHit(node, targetRect, budget, cs) {
  var r, i, kids;
  if (budget.left <= 0 || !capOverlayVisible(node, cs)) return false;
  budget.left--;
  cs = cs || win.getComputedStyle(node);
  r = node.getBoundingClientRect();
  if (capRectsHit(r, targetRect) && capHasOwnPaint(node, cs)) return true;
  if (cs.overflow !== 'visible' && !capRectsHit(r, targetRect)) return false;
  kids = node.children;
  for (i = 0; i < kids.length; i++) {
    if (capHasOverlayHit(kids[i], targetRect, budget)) return true;
  }
  return false;
}
function capIsTransparentBg(cs) {
  var bg = cs && cs.backgroundColor, m;
  if (!bg || bg === 'transparent') return true;
  m = /^rgba\(\s*\d+\s*,\s*\d+\s*,\s*\d+\s*,\s*([0-9.]+)\s*\)$/.exec(bg);
  return !!m && parseFloat(m[1]) < 1;
}
function capIsOverlayTarget(el, cs) {
  if (!el || el.nodeType !== 1 || !cs) return false;
  if (el.tagName === 'CANVAS') return capIsTransparentBg(cs);
  if (CAP_MEDIA.test(el.tagName)) return false;
  return cs.position !== 'static' && capIsTransparentBg(cs);
}
function capHasMediaHit(node, targetRect, budget, cs) {
  var r, i, kids;
  if (budget.left <= 0 || !capOverlayVisible(node, cs)) return false;
  budget.left--;
  cs = cs || win.getComputedStyle(node);
  r = node.getBoundingClientRect();
  if (CAP_MEDIA.test(node.tagName) && capRectsHit(r, targetRect)) return true;
  if (cs.overflow !== 'visible' && !capRectsHit(r, targetRect)) return false;
  kids = node.children;
  for (i = 0; i < kids.length; i++) {
    if (capHasMediaHit(kids[i], targetRect, budget)) return true;
  }
  return false;
}
// Return the nearest ancestor containing a visible overlay painting above `el` inside `elRect`, or (when `el` is a canvas/transparent positioned overlay) a visible underlying intersecting IMG/VIDEO/CANVAS layer.
function capOverlayAncestor(el, elRect, checkBelow) {
  var cur = el, parent, kids, curIdx, curCs, i, sib, sibCs, above, wantBelow, budget = { left: CAP_OVERLAY_VISIT_LIMIT };
  if (!el || !elRect || elRect.width <= 0 || elRect.height <= 0 || el === doc.body || el === doc.documentElement) return null;
  wantBelow = checkBelow !== false && capIsOverlayTarget(el, win.getComputedStyle(el));
  while (cur && cur !== doc.body && cur !== doc.documentElement) {
    parent = cur.parentElement;
    if (!parent || parent.nodeType !== 1 || parent === doc.documentElement) break;
    kids = parent.children;
    curIdx = -1;
    for (i = 0; i < kids.length; i++) { if (kids[i] === cur) { curIdx = i; break; } }
    if (curIdx >= 0) {
      curCs = win.getComputedStyle(cur);
      for (i = 0; i < kids.length; i++) {
        if (i === curIdx) continue;
        sib = kids[i];
        if (!capOverlayVisible(sib)) continue;
        sibCs = win.getComputedStyle(sib);
        above = capPaintsAbove(sibCs, i, curCs, curIdx);
        if (above && capHasOverlayHit(sib, elRect, budget, sibCs)) return parent;
        if (!above && wantBelow && capHasMediaHit(sib, elRect, budget, sibCs)) return parent;
      }
    }
    cur = parent;
  }
  return null;
}
// Pin position:fixed (and escaped absolute) clones relative to `ancRect` so they stay aligned inside the cropped foreignObject.
function capPinFixed(pairs, ancRect) {
  var root = pairs[0] && pairs[0].src, i, p, pos, op, r;
  for (i = 1; i < pairs.length; i++) {
    p = pairs[i];
    pos = p.styles && p.styles.position;
    if (pos !== 'fixed' && pos !== 'absolute') continue;
    op = p.src.offsetParent;
    if (pos === 'absolute' && (!op || op === root || (root && root.contains(op)))) continue;
    r = p.src.getBoundingClientRect();
    p.dst.style.position = 'absolute';
    p.dst.style.left = (r.left - ancRect.left) + 'px';
    p.dst.style.top = (r.top - ancRect.top) + 'px';
    p.dst.style.right = 'auto';
    p.dst.style.bottom = 'auto';
    p.dst.style.margin = '0';
  }
}
function capApplyCropRoot(clone, rect) {
  clone.style.position = 'relative';
  clone.style.left = '0'; clone.style.top = '0';
  clone.style.right = 'auto'; clone.style.bottom = 'auto';
  clone.style.transform = 'none';
  clone.style.width = rect.width + 'px';
  clone.style.height = rect.height + 'px';
  clone.style.boxSizing = 'border-box';
}
