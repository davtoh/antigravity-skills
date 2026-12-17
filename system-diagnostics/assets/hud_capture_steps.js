/* Frontier debug HUD: run a capture in steps so the tab stays responsive and the status line can follow it (OBS-015 A).
   Shared bundle scope, used by hud_capture.js and hud_attach.js; ES5.
   H.capture calls opts.onStep(step, pct, pass): 'clone', 'inline' (pct 0..100), 'serialize', 'paint'; H.captureObservation adds 'upload'.
   pass is 2 when cross-origin images force a second run. */
var CAP_SLICE_MS = 40, CAP_MS_PER_NODE = 0.7; /* cost measured in Chrome, 2026-12-16 */
H.BIG_PAGE = 10000;
// Let the browser handle input and paint. MessageChannel, unlike setTimeout, is not throttled in a background tab.
function capYield() {
  return new Promise(function (ok) {
    if (!win.MessageChannel) { win.setTimeout(ok, 0); return; }
    var ch = new win.MessageChannel();
    ch.port1.onmessage = function () { ch.port1.close(); ok(); };
    ch.port2.postMessage(0);
  });
}
// Wait until the last status text is on screen, before a step that blocks. A hidden tab has no frames: the timer covers it.
function capPainted() {
  return new Promise(function (ok) {
    win.setTimeout(ok, 200);
    win.requestAnimationFrame(function () { capYield().then(ok); });
  });
}
// Pair every live element with its clone in one go: after a yield the page may have changed and child indexes no longer match.
// The HUD is taken out of the clone here, so it can stay visible and show progress.
function capPairs(root, clone) {
  var pairs = [], drop = [];
  function walk(src, dst, inMedia, up) {
    var sk = src.children, dk = dst.children, media = CAP_MEDIA.test(src.tagName), pair = { src: src, dst: dst, media: media && !inMedia, up: up }, i;
    pairs.push(pair); // parents first: capInline compares with the parent's styles
    for (i = 0; i < sk.length; i++) {
      if (!dk[i]) continue;
      if (sk[i] === H.panelEl) drop.push(dk[i]); else walk(sk[i], dk[i], inMedia || media, pair);
    }
  }
  walk(root, clone, false, null);
  drop.forEach(function (d) { d.parentNode.removeChild(d); });
  capLiveState(pairs);
  return pairs;
}
// Computed width/height of a content-box element leave out the scrollbar it carries; written back as is, the clone would shrink by its size.
function capBarSize(src, cs) {
  if (cs.boxSizing === 'border-box' || !src.clientWidth) return '';
  var bw = src.offsetWidth - src.clientWidth - (parseFloat(cs.borderLeftWidth) || 0) - (parseFloat(cs.borderRightWidth) || 0),
    bh = src.offsetHeight - src.clientHeight - (parseFloat(cs.borderTopWidth) || 0) - (parseFloat(cs.borderBottomWidth) || 0), t = '';
  if (bw > 0.5) t += 'width:' + (parseFloat(cs.width) + bw) + 'px;';
  if (bh > 0.5) t += 'height:' + (parseFloat(cs.height) + bh) + 'px;';
  return t;
}
// Inline styles in slices of CAP_SLICE_MS; say(pct) after each slice.
function capInlineAll(pairs, say) {
  var i = 0, defaults = capDefaults();
  function slice() {
    var end = Date.now() + CAP_SLICE_MS;
    while (i < pairs.length && Date.now() < end) {
      capInline(pairs[i], defaults);
      capFilterSheet(pairs[i].src, pairs[i].dst);
      i++;
    }
    say(Math.floor(100 * i / pairs.length));
    return i < pairs.length ? capYield().then(slice) : null;
  }
  return capYield().then(slice).then(defaults.close, function (e) { defaults.close(); throw e; });
}
H.stepText = function (step, pct, pass, full) {
  var text = { clone: full ? 'Cloning the page' : 'Cloning the element', inline: 'Inlining styles ' + pct + '%', upload: 'Uploading' }[step] || 'Painting';
  return text + (pass === 2 ? ' (second pass, for images from other sites)' : '') + '...';
};
// Full page on a large document needs a second click. Returns the warning, or '' to go ahead; `key` names the card or dialog asking.
var capArmed = null;
H.bigPageWarning = function (key) {
  var n = doc.querySelectorAll('*').length - (H.panelEl && H.panelEl.querySelectorAll ? H.panelEl.querySelectorAll('*').length + 1 : 0), again = capArmed === key;
  capArmed = null;
  if (n < H.BIG_PAGE || again) return '';
  capArmed = key;
  return 'Large page: ' + String(n).replace(/\B(?=(\d{3})+$)/g, ',') + ' nodes, about ' + Math.round(n * CAP_MS_PER_NODE / 1000) + ' s. Choose Full page again to capture';
};
