/* Frontier debug HUD: paint ::before and ::after in a capture (OBS-045; shared bundle scope, used by hud_capture_steps.js). ES5.
   Inline styles cannot describe a pseudo-element, and its rule often lives in a sheet the clone does not carry. So the ones the page
   paints get a rule built from their computed styles, tied to the clone by an attribute. Elements that look the same share one rule:
   with a rule each, a page with 2,000 of them took 26% longer. Only the clone is changed. */
var CAP_PSEUDO_ATTR = 'data-frontier-ps-', CAP_PSEUDO_SIDES = ['before', 'after'];
var CAP_PSEUDO_IMAGES = ['content', 'background-image', 'mask-image', '-webkit-mask-image', 'border-image-source', 'list-style-image'];
// Images that an SVG picture cannot load: it only takes data: URLs.
function capPseudoImages(v, urls) {
  CAP_PSEUDO_IMAGES.forEach(function (p) {
    var re = /url\("?((?!data:|#)[^")]+)/gi, m;
    while ((m = re.exec(v[p] || ''))) if (urls.indexOf(m[1]) === -1) urls.push(m[1]);
  });
}
// Same rule as capInline: leave out what the browser default (a plain span) and the parent both already say.
function capPseudoCss(v, pair, d) {
  var t = '', p;
  for (p in v) if (!d || capNeeded(p, v, d, pair.styles, pair.src, false)) t += p + ':' + (capFollows(p, v) ? 'currentcolor' : v[p]) + ';';
  return t + 'animation:none;transition:none;'; // the styles are those of this moment: a carried @keyframes must not restart
}
// Call after capInline, which fills pair.styles. Cheap for most elements: two reads of `content`.
function capPseudo(pair, defaults, acc) {
  var out = acc.pseudo;
  if (!pair.styles || pair.styles.display === 'none' || CAP_MEDIA.test(pair.src.tagName)) return;
  CAP_PSEUDO_SIDES.forEach(function (side) {
    var cs = win.getComputedStyle(pair.src, '::' + side), content = cs.content, css = 'content:none', v;
    if (content && content !== 'none' && content !== 'normal' && cs.display !== 'none') {
      v = capSnap(cs);
      capPseudoImages(v, out.urls);
      css = capPseudoCss(v, pair, defaults.of(doc.createElement('span')));
    } else if (pair.src.localName !== 'q') return; // the browser itself adds quotes to <q>: say so when the page turned them off
    css = '::' + side + '{' + css + '}';
    if (!out.ids[css]) out.ids[css] = String(out.rules.push(css));
    pair.dst.setAttribute(CAP_PSEUDO_ATTR + side, out.ids[css]);
  });
}
// The CSS for the picture. One note for all images: the store keeps few notes per shot.
function capPseudoSheet(acc) {
  var urls = acc.pseudo.urls;
  if (urls.length) acc.failures.push('pseudo-element image not captured: ' + urls[0].slice(0, 120) + (urls.length > 1 ? ' and ' + (urls.length - 1) + ' more' : ''));
  return acc.pseudo.rules.map(function (css, i) { return '[' + CAP_PSEUDO_ATTR + css.slice(2, css.indexOf('{')) + '="' + (i + 1) + '"]' + css; }).join('\n');
}
// A renamed tag (hud_capture_xml.js) keeps its rules.
function capPseudoCopy(from, to) {
  CAP_PSEUDO_SIDES.forEach(function (side) {
    var name = CAP_PSEUDO_ATTR + side;
    if (from.hasAttribute(name)) to.setAttribute(name, from.getAttribute(name));
  });
}
