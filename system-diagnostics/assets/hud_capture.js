/* Frontier debug HUD: in-page element/page capture (tiers 1, 2, 5; shared bundle scope, uses H and win/doc). ES5, no CDP.
   H.capture(target, opts) -> Promise<{png, tier, size, dpr, failures[], rect, tag}>.
   target: Element, or null/undefined with opts.full for the whole page. opts: {full, maxPixels, timeoutMs}.
   Tier 1 = direct (foreignObject for subtrees, drawImage for media roots); tier 2 = tier 1 after reloading
   tainted cross-origin images with crossOrigin='anonymous'; tier 5 = placeholder (png null, failures say why). */
var CAP_NS = 'http://www.w3.org/2000/svg', CAP_MEDIA = /^(CANVAS|VIDEO|IMG)$/, CAP_MAX_PIXELS = 16000000;
function capInline(src, dst) {
  var cs = win.getComputedStyle(src), t = '', i, sk = src.children, dk = dst.children;
  for (i = 0; i < cs.length; i++) t += cs[i] + ':' + cs.getPropertyValue(cs[i]) + ';';
  dst.setAttribute('style', t);
  for (i = 0; i < sk.length; i++) if (dk[i]) capInline(sk[i], dk[i]);
}
function capCorsImage(src) {
  return new Promise(function (resolve, reject) {
    var img = new win.Image(), url = src.currentSrc || src.src;
    if (!url) { reject(new Error('no_src')); return; }
    img.crossOrigin = 'anonymous';
    img.onload = function () { resolve(img); };
    img.onerror = function () { reject(new Error('cors_blocked')); };
    img.src = url;
  });
}
function capRaster(source, w, h, dpr) {
  var c = doc.createElement('canvas');
  c.width = Math.max(1, Math.ceil(w * dpr)); c.height = Math.max(1, Math.ceil(h * dpr));
  c.getContext('2d').drawImage(source, 0, 0, c.width, c.height);
  return c.toDataURL('image/png');
}
function capIsTaint(e) { return !!e && (e.name === 'SecurityError' || /tainted|insecure/i.test(String(e.message || e))); }
// Rasterise one media element. Returns a Promise of {url, tier}; rejects with {taint, error, tag, src}.
function capMedia(el, dpr, allowCors) {
  var r = el.getBoundingClientRect();
  return new Promise(function (resolve, reject) {
    var fail = function (e, usedCors) { reject({ taint: capIsTaint(e) || !!usedCors, error: e, tag: el.tagName, src: el.currentSrc || el.src || '' }); };
    try { resolve({ url: capRaster(el, r.width, r.height, dpr), tier: 1 }); return; } catch (e1) {
      if (!allowCors || el.tagName !== 'IMG' || !capIsTaint(e1)) { fail(e1, false); return; }
    }
    capCorsImage(el).then(function (img) {
      try { resolve({ url: capRaster(img, r.width, r.height, dpr), tier: 2 }); } catch (e2) { fail(e2, true); }
    }, function (e3) { fail(e3, true); });
  });
}
// Replace media nodes inside the clone with <img> data URLs; collect failures and the highest tier used.
function capSwap(src, dst, dpr, allowCors, acc) {
  var sk = src.children, dk = dst.children, jobs = [], i;
  function one(s, d) {
    return capMedia(s, dpr, allowCors).then(function (res) {
      var img = doc.createElement('img'), r = s.getBoundingClientRect();
      img.setAttribute('style', d.getAttribute('style') || '');
      img.style.width = r.width + 'px'; img.style.height = r.height + 'px'; img.src = res.url;
      if (res.tier > acc.tier) acc.tier = res.tier;
      d.parentNode.replaceChild(img, d);
    }, function (f) {
      acc.failures.push((f.taint ? 'tainted ' : 'raster_failed ') + f.tag.toLowerCase() + (f.src ? ' ' + String(f.src).slice(0, 120) : ''));
      if (f.taint) acc.tainted = true;
      d.removeAttribute('src');
    });
  }
  for (i = 0; i < sk.length; i++) {
    if (!dk[i]) continue;
    if (CAP_MEDIA.test(sk[i].tagName)) jobs.push(one(sk[i], dk[i])); else jobs.push(capSwap(sk[i], dk[i], dpr, allowCors, acc));
  }
  return Promise.all(jobs);
}
function capScale(w, h, dpr, maxPixels) {
  var px = w * dpr * h * dpr, k = px > maxPixels ? Math.sqrt(maxPixels / px) : 1;
  return Math.max(0.01, dpr * k);
}
function capSubtree(root, rect, full, opts, allowCors, acc) {
  var clone = root.cloneNode(true), w = Math.ceil(rect.width), h = Math.ceil(rect.height);
  capInline(root, clone);
  return capSwap(root, clone, win.devicePixelRatio || 1, allowCors, acc).then(function () {
    clone.style.margin = '0'; if (!full) clone.style.position = 'static';
    var svg = '<svg xmlns="' + CAP_NS + '" width="' + w + '" height="' + h + '"><foreignObject width="100%" height="100%">' +
      new win.XMLSerializer().serializeToString(clone).replace(/^<(\w+)/, '<$1 xmlns="http://www.w3.org/1999/xhtml"') + '</foreignObject></svg>';
    var img = new win.Image(), scale = capScale(w, h, win.devicePixelRatio || 1, opts.maxPixels || CAP_MAX_PIXELS);
    return new Promise(function (resolve, reject) {
      img.onload = function () {
        var c = doc.createElement('canvas'), x;
        c.width = Math.max(1, Math.floor(w * scale)); c.height = Math.max(1, Math.floor(h * scale));
        x = c.getContext('2d'); x.scale(scale, scale); x.drawImage(img, 0, 0);
        resolve({ png: c.toDataURL('image/png'), size: { w: c.width, h: c.height } });
      };
      img.onerror = function () { reject(new Error('svg_decode_failed')); };
      img.src = 'data:image/svg+xml;charset=utf-8,' + win.encodeURIComponent(svg);
    });
  });
}
function capRectOf(el, full) {
  if (full || !el) { var d = doc.documentElement; return { left: 0, top: 0, width: d.scrollWidth, height: d.scrollHeight }; }
  return el.getBoundingClientRect();
}
function capPlaceholder(el, rect, dpr, failures) {
  return { png: null, tier: 5, size: null, dpr: dpr, failures: failures.slice(), tag: el ? el.tagName.toLowerCase() : 'html',
           rect: { x: Math.round(rect.left), y: Math.round(rect.top), w: Math.round(rect.width), h: Math.round(rect.height) },
           capture_failed: failures.length ? failures[failures.length - 1] : 'unknown' };
}
function capAttempt(el, rect, full, opts, allowCors) {
  var acc = { tier: 1, failures: [], tainted: false }, dpr = win.devicePixelRatio || 1;
  if (!full && el && CAP_MEDIA.test(el.tagName)) {
    return capMedia(el, dpr, allowCors).then(function (res) {
      return { png: res.url, tier: res.tier, size: { w: Math.ceil(rect.width * dpr), h: Math.ceil(rect.height * dpr) }, acc: acc };
    });
  }
  return capSubtree(full ? doc.documentElement : el, rect, full, opts, allowCors, acc).then(function (res) {
    return { png: res.png, tier: acc.tier, size: res.size, acc: acc };
  });
}
H.capture = function (target, opts) {
  opts = opts || {};
  var full = !!opts.full || !target, el = full ? null : target, rect = capRectOf(el, full), dpr = win.devicePixelRatio || 1, failures = [];
  function done(r) {
    var all = failures.concat(r.acc.failures);
    return { png: r.png, tier: r.tier, size: r.size, dpr: dpr, failures: all, tag: el ? el.tagName.toLowerCase() : 'html',
             rect: { x: Math.round(rect.left), y: Math.round(rect.top), w: Math.round(rect.width), h: Math.round(rect.height) } };
  }
  return capAttempt(el, rect, full, opts, false).then(function (r) {
    if (!r.acc.tainted) return done(r);
    failures.push('tier1: tainted cross-origin media');
    return capAttempt(el, rect, full, opts, true).then(done);
  }, function (e1) {
    failures.push('tier1: ' + (e1 && (e1.name || e1.message || (e1.error && e1.error.name)) || 'error'));
    if (!(e1 && e1.taint) && !capIsTaint(e1)) return capPlaceholder(el, rect, dpr, failures);
    return capAttempt(el, rect, full, opts, true).then(done, function (e2) {
      failures.push('tier2: ' + (e2 && (e2.error && e2.error.message || e2.message) || 'cors_failed'));
      return capPlaceholder(el, rect, dpr, failures);
    });
  }).then(null, function (e) {
    failures.push('error: ' + (e && e.message || 'unknown'));
    return capPlaceholder(el, rect, dpr, failures);
  });
};
