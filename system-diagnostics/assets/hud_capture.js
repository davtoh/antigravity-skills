/* Frontier debug HUD: in-page element/page capture (tiers 1, 2, 5; shared bundle scope, uses H and win/doc). ES5, no CDP.
   H.capture(target, opts) -> Promise<{png, tier, size, dpr, failures[], rect, tag}>.
   target: Element, or null/undefined with opts.full for the whole page. opts: {full, maxPixels, timeoutMs, retryMs, onStep} (onStep: see hud_capture_steps.js).
   Tier 1 = direct (foreignObject for subtrees, drawImage for media roots); tier 2 = tier 1 after reloading
   tainted cross-origin images with crossOrigin='anonymous'; tier 5 = placeholder (png null, failures say why; `fetch_url` set for a cross-origin <img> so the upload step can try tier 3). */
var CAP_NS = 'http://www.w3.org/2000/svg', CAP_MEDIA = /^(CANVAS|VIDEO|IMG)$/, CAP_MAX_PIXELS = 16000000, CAP_MAX_SIDE = 65535;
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
// A canvas Chrome cannot encode (e.g. a side over 65535 px) yields 'data:,' without throwing: report it as a failure.
function capPng(c) {
  var url = c.toDataURL('image/png');
  if (url.indexOf('data:image/png;base64,') !== 0) throw new Error('empty_png');
  return url;
}
function capRaster(source, w, h, dpr) {
  var c = doc.createElement('canvas');
  c.width = Math.max(1, Math.ceil(w * dpr)); c.height = Math.max(1, Math.ceil(h * dpr));
  c.getContext('2d').drawImage(source, 0, 0, c.width, c.height);
  return capPng(c);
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
function capSwap(pairs, dpr, allowCors, acc) {
  function one(s, d) {
    return capMedia(s, dpr, allowCors).then(function (res) {
      var img = doc.createElement('img'), r = s.getBoundingClientRect();
      img.setAttribute('style', d.getAttribute('style') || '');
      img.style.width = r.width + 'px'; img.style.height = r.height + 'px'; img.src = res.url;
      if (res.tier > acc.tier) acc.tier = res.tier;
      d.parentNode.replaceChild(img, d);
    }, function (f) {
      acc.failures.push((f.taint ? 'tainted ' : 'raster_failed ') + f.tag.toLowerCase() + (f.src ? ' ' + String(f.src).slice(0, 120) : ''));
      if (f.taint) { acc.tainted = true; if (s === acc.rootEl) acc.rootTainted = true; }
      d.removeAttribute('src');
    });
  }
  return Promise.all(pairs.filter(function (p) { return p.media; }).map(function (p) { return one(p.src, p.dst); }));
}
function capScale(w, h, dpr, maxPixels) {
  var px = w * dpr * h * dpr, k = px > maxPixels ? Math.sqrt(maxPixels / px) : 1;
  return Math.min(Math.max(0.01, dpr * k), CAP_MAX_SIDE / Math.max(w, h, 1));
}
// Decode the SVG and draw it on a canvas. Resolves {png, size}.
function capPaint(svg, w, h, scale) {
  return new Promise(function (resolve, reject) {
    var img = new win.Image();
    img.onload = function () {
      var c = doc.createElement('canvas'), x;
      c.width = Math.max(1, Math.floor(w * scale)); c.height = Math.max(1, Math.floor(h * scale));
      x = c.getContext('2d'); x.scale(scale, scale); x.drawImage(img, 0, 0);
      try { resolve({ png: capPng(c), size: { w: c.width, h: c.height } }); } catch (e) { reject(e); }
    };
    img.onerror = function () { reject(new Error('svg_decode_failed')); };
    img.src = 'data:image/svg+xml;charset=utf-8,' + win.encodeURIComponent(svg);
  });
}
// fonts: @font-face CSS (hud_capture_look.js) and pseudo-element rules (hud_capture_pseudo.js); back: markup painted behind the clone.
function capSvg(clone, w, h, fonts, back, crop) {
  // XMLSerializer already writes the root xmlns; adding another is malformed XML that strict Chrome parsers reject.
  var xml = new win.XMLSerializer().serializeToString(clone), fo;
  if (!xml) throw new Error('serialize_empty'); // seen at 50k nodes: would paint a blank page as tier 1
  fo = crop ? '<foreignObject x="' + (-crop.dx) + '" y="' + (-crop.dy) + '" width="' + crop.w + '" height="' + crop.h + '">' + xml + '</foreignObject>'
    : '<foreignObject width="100%" height="100%">' + xml + '</foreignObject>';
  return '<svg xmlns="' + CAP_NS + '" width="' + w + '" height="' + h + '">' + (fonts ? '<style>' + capXmlEscape(fonts) + '</style>' : '') + back + fo + '</svg>';
}
function capSubtree(root, rect, full, opts, allowCors, acc, cropRect) {
  var out = cropRect || rect, w = Math.ceil(out.width), h = Math.ceil(out.height), dpr = win.devicePixelRatio || 1, clone, pairs, svg, fonts, back = '';
  var crop = cropRect ? { dx: cropRect.left - rect.left, dy: cropRect.top - rect.top, w: Math.ceil(rect.width), h: Math.ceil(rect.height) } : null;
  function step(name, pct) { if (opts.onStep) opts.onStep(name, pct, allowCors ? 2 : 1); }
  step('clone');
  return capPainted().then(function () {
    if (!full) back = capBackdrop(root, out, w, h, acc);
    clone = root.cloneNode(true); pairs = capPairs(root, clone);
    step('inline', 0);
    return capInlineAll(pairs, function (pct) { step('inline', pct); }, acc);
  }).then(function () {
    if (crop) capPinFixed(pairs, rect);
    return Promise.all([capFonts(acc), capSwap(pairs, dpr, allowCors, acc)]);
  }).then(function (got) {
    fonts = got[0] + '\n' + capPseudoSheet(acc);
    step('serialize');
    return capPainted();
  }).then(function () {
    clone.style.margin = '0'; if (crop) capApplyCropRoot(clone, rect); else if (!full) clone.style.position = 'static';
    capCleanClone(clone);
    return capYield();
  }).then(function () {
    svg = capSvg(clone, w, h, fonts, back, crop);
    step('paint');
    return capPainted();
  }).then(function () { return capPaint(svg, w, h, capScale(w, h, dpr, opts.maxPixels || CAP_MAX_PIXELS)); });
}
function capRectOf(el, full) {
  if (full || !el) { var d = doc.documentElement; return { left: 0, top: 0, width: d.scrollWidth, height: d.scrollHeight }; }
  return el.getBoundingClientRect();
}
// Tier 3 candidate: a cross-origin <img> the sidecar may download itself (public http(s) URL); never for containers.
function capFetchUrl(el) {
  var u = el && el.tagName === 'IMG' ? String(el.currentSrc || el.src || '') : '';
  return /^https?:\/\//i.test(u) && u.indexOf(win.location.origin + '/') !== 0 ? u : '';
}
function capPlaceholder(el, rect, dpr, failures) {
  return { fetch_url: capFetchUrl(el), png: null, tier: 5, size: null, dpr: dpr, failures: failures.slice(), tag: el ? el.tagName.toLowerCase() : 'html',
           rect: { x: Math.round(rect.left), y: Math.round(rect.top), w: Math.round(rect.width), h: Math.round(rect.height) },
           capture_failed: failures.length ? failures[failures.length - 1] : 'unknown' };
}
function capAttempt(el, rect, full, opts, allowCors) {
  var acc = { tier: 1, failures: [], tainted: false, rootEl: el }, dpr = win.devicePixelRatio || 1;
  var anc = !full && el ? capOverlayAncestor(el, rect, true) : null, isMedia = !full && el && CAP_MEDIA.test(el.tagName);
  function mediaOnly() {
    return capMedia(el, dpr, allowCors).then(function (res) {
      return { png: res.url, tier: res.tier, size: { w: Math.ceil(rect.width * dpr), h: Math.ceil(rect.height * dpr) }, acc: acc };
    });
  }
  function fallback(e) {
    acc.failures.push('overlay composite failed: ' + capErrText(e) + '; fell back to ' + (isMedia ? 'media' : 'element'));
    return isMedia ? mediaOnly() : capSubtree(el, rect, false, opts, allowCors, acc).then(function (r) { return { png: r.png, tier: acc.tier, size: r.size, acc: acc }; });
  }
  if (isMedia && !anc) return mediaOnly();
  return capSubtree(anc || (full ? doc.documentElement : el), anc ? anc.getBoundingClientRect() : rect, full, opts, allowCors, acc, anc ? rect : null).then(function (res) {
    if (anc && isMedia && allowCors && acc.rootTainted) return mediaOnly();
    return { png: res.png, tier: acc.tier, size: res.size, acc: acc };
  }, function (e) { if (!anc) throw e; return fallback(e); });
}
// Readable reason for a failure record: plain Errors carry it in .message (e.g. svg_decode_failed), not .name.
function capErrText(e) {
  var x = e && e.error ? e.error : e, m = x && x.message ? String(x.message) : '';
  if (!x) return 'error';
  if (x.name && x.name !== 'Error') return x.name + (m ? ' ' + m : '');
  return m || x.name || String(x);
}
function capOnce(target, opts) {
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
    failures.push('tier1: ' + capErrText(e1));
    if (!(e1 && e1.taint) && !capIsTaint(e1)) return capPlaceholder(el, rect, dpr, failures);
    return capAttempt(el, rect, full, opts, true).then(done, function (e2) {
      failures.push('tier2: ' + (capErrText(e2) || 'cors_failed'));
      return capPlaceholder(el, rect, dpr, failures);
    });
  }).then(null, function (e) {
    failures.push('error: ' + (e && e.message || 'unknown'));
    return capPlaceholder(el, rect, dpr, failures);
  });
}
// OBS-005: a non-taint tier 5 on a picked element may be transient; retry once after a pause. Full page never retries:
// its failures are deterministic and a second pass doubles the main-thread cost.
// Taint failures (a tier2 entry) and tier 3 candidates (fetch_url) are deterministic and go straight to the placeholder.
var CAP_RETRY_MS = 150;
// OBS-028: a part of an SVG (a <path>) cloned without its <svg> has no viewport and draws nothing: shoot the outermost <svg>.
function capSvgRoot(el) {
  while (el && el.ownerSVGElement) el = el.ownerSVGElement;
  return el;
}
H.capture = function (target, opts) {
  opts = opts || {};
  target = capSvgRoot(target);
  return capOnce(target, opts).then(function (r) {
    var taint = r.failures.some(function (f) { return f.indexOf('tier2:') === 0; });
    if (r.tier !== 5 || r.fetch_url || taint || opts.full || !target) return r;
    return new Promise(function (ok) { win.setTimeout(ok, opts.retryMs == null ? CAP_RETRY_MS : opts.retryMs); }).then(function () {
      return capOnce(target, opts);
    }).then(function (r2) {
      r2.failures = r.failures.map(function (f) { return 'attempt1: ' + f; }).concat(r2.failures);
      if (r2.capture_failed) r2.capture_failed = r2.failures[r2.failures.length - 1];
      return r2;
    });
  });
};
/* Drawer glue: capture the elements an observation points at (or the full page), upload each PNG, keep thumbnails in memory
   (after a reload hud_shot_thumbs.js loads them from the store).
   H.capThumbs[id][n] = data URL of shot n (OBS-007: each upload adds a shot, so thumbnails are per shot, never replaced). */
H.capThumbs = {};
H.deleteShot = function (id, n) {
  return H.req(H.baseEndpoint + '/observations/' + encodeURIComponent(id) + '/screenshot/' + encodeURIComponent(String(n)), 'DELETE').then(function (r) {
    if (r && r.http === 200 && H.capThumbs[id]) delete H.capThumbs[id][n];
    return r;
  });
};
// The x on a shot chip only marks it (H.removeShotAction in hud_shot_stage.js); Save sends deleteShot (OBS-031).
// Which picks to shoot (capPicked, capResolve: skips those that already have a shot) lives in hud_capture_pick.js (OBS-032).
var CAP_PICK_FIRST = 'Pick an element first: Attach > Pick element (or Pick in the dialog), then Attach > Capture picked (or Full page)';
function capUpload(id, res) {
  var body = { tier: res.tier, size: res.size, dpr: res.dpr, failures: res.failures, tag: res.tag, rect: res.rect, selector: res.selector || undefined },
      url = H.baseEndpoint + '/observations/' + encodeURIComponent(id) + '/screenshot';
  if (res.png) body.png = res.png;
  if (res.origin) body.origin = res.origin;
  if (res.filename) body.filename = res.filename;
  if (res.capture_failed) body.capture_failed = res.capture_failed;
  if (res.no_evict) body.no_evict = true; /* agent captures (hud_requests.js): the store answers 409 shot_cap instead of dropping the oldest */
  function send(b) {
    return H.req(url, 'POST', b).then(function (r) {
      if (res.png && r.http === 201 && r.n != null) (H.capThumbs[id] = H.capThumbs[id] || {})[r.n] = res.png;
      return r;
    });
  }
  if (res.png || !res.fetch_url) return send(body);
  // Tier 3: ask the sidecar to download the image; if it refuses, store the placeholder and say why.
  return H.req(url, 'POST', { fetch_url: res.fetch_url, dpr: res.dpr, tag: res.tag, rect: res.rect, failures: res.failures, selector: body.selector, no_evict: res.no_evict || undefined }).then(function (r) {
    if (r.http === 201) { res.tier = 3; return r; }
    if (res.no_evict && r.http === 409 && r.error === 'shot_cap') return r;
    body.failures = res.failures.concat('tier3: ' + (r.error || r.http) + (r.message ? ' ' + String(r.message).slice(0, 80) : '')).slice(-10);
    return send(body);
  });
}
/* Resolves {results, skipped, message}: captures without uploading (no id needed). One at a time: the tab stays usable meanwhile, so a
   second click can arrive. Each result carries the selector it was taken from; item.shot_selectors lists picks to skip. */
var capBusy = false;
H.captureShots = function (item, full, onStep) {
  var plan = full ? { targets: [{ el: null, selector: '' }], picked: 0, skipped: 0 } : capResolve(item), out = [];
  if (!full && !plan.picked) return Promise.resolve({ results: [], message: CAP_PICK_FIRST });
  if (H.nothingNew(plan)) return Promise.resolve({ results: [], skipped: plan.skipped, nothing_new: true, message: H.nothingNewText(plan) });
  if (!plan.targets.length) return Promise.resolve({ results: [], message: H.missingText(item) });
  if (capBusy) return Promise.resolve({ results: [], message: 'Another capture is still running, try again when it ends' });
  capBusy = true;
  return plan.targets.reduce(function (p, t) {
    return p.then(function () { return H.capture(t.el, { full: full, onStep: onStep }).then(function (res) {
      if (t.selector) res.selector = t.selector;
      if (t.container) res.failures = ['picked element is hidden now: shot its container'].concat(res.failures);
      out.push(res);
    }); });
  }, Promise.resolve()).then(function () {
    capBusy = false;
    return { results: out, skipped: plan.skipped, missing: plan.missing, containers: plan.targets.filter(function (t) { return t.container; }).length };
  }, function (e) {
    capBusy = false;
    return { results: [], message: 'Capture failed: ' + (e && e.message || 'error') };
  });
};
// Resolves {http, count, tier, message}: uploads captured shots in order; http 201 only when every upload succeeded.
// H.onShotState (hud_attach.js) hears 'uploading' for each shot, then 'done' or 'error' with the reason.
H.uploadShots = function (id, results) {
  var last = { http: 201 }, bad = null;
  results.forEach(function (res) { H.onShotState(id, res, 'uploading'); });
  return results.reduce(function (p, res) {
    return p.then(function () { return capUpload(id, res); }).then(null, function (e) {
      return { http: 0, message: 'Upload failed: ' + (e && e.message || 'error') };
    }).then(function (r) {
      last = r; last.tier = res.tier;
      if (r.http !== 201 && !bad) bad = r;
      H.onShotState(id, res, r.http === 201 ? 'done' : 'error', '(' + (r.http || '?') + '): ' + (r.message || 'error'));
    });
  }, Promise.resolve()).then(function () { var r = bad || last; r.count = results.length; return r; });
};
// Resolves {http, count, tier, message}: capture then upload to an existing observation.
H.captureObservation = function (item, full, onStep) {
  if (!item || !item.id) return Promise.resolve({ http: 0, message: 'No observation to attach to' });
  return H.captureShots(item, full, onStep).then(function (c) {
    if (!c.results.length) return { http: 0, message: c.message };
    if (onStep) onStep('upload');
    return H.uploadShots(item.id, c.results).then(function (r) { r.skipped = c.skipped; r.missing = c.missing; r.containers = c.containers; return r; });
  });
};
// Drawer button handler: say(text, refresh) reports progress and the outcome. Capture picked skips picks that already have a shot.
H.captureAction = function (item, full, say) {
  if (!item || !item.id) { say('Observation not found in the list: reload Observations and retry'); return; }
  if (!full && !capPicked(item).length) { say(CAP_PICK_FIRST); return; }
  var it = { id: item.id, page_path: item.page_path, site: item.site, elements: capPicked(item), shot_selectors: H.shotSelectors(item.id, item.screenshots) },
      plan = full ? null : capResolve(it), warn;
  if (H.nothingNew(plan)) { say(H.nothingNewText(plan)); return; }
  warn = H.captureWarning(item.id, full, (item.screenshots || []).length + H.uploadingShots(item.id), full ? 1 : plan.picked - plan.skipped);
  if (warn) { say(warn); return; }
  say(H.captureStartText(plan, full));
  H.captureObservation(it, full, function (step, pct, pass) { say(H.stepText(step, pct, pass, full)); }).then(function (res) {
    var good = res && res.http === 201;
    say(good ? 'Captured ' + res.count + ' for ' + item.id + ' (tier ' + res.tier + ')' + H.skipNote(res) : 'Capture failed (' + ((res && res.http) || '?') + '): ' + ((res && res.message) || 'error'), good);
  });
};
