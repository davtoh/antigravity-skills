/* Frontier debug HUD: composer counter, linked follow-ups (OBS-101/111/132), exact-ID lookup (OBS-102) and panel drag. ES5. */
H.updateMsgCount = function (p) {
  var msg = p && p.querySelector('[data-a=msg]'), out = p && p.querySelector('[data-a=msg-count]');
  if (!msg || !out) return;
  var n = String(msg.value || '').replace(/^\s+|\s+$/g, '').length, max = H.MAX_MESSAGE;
  out.textContent = n + '/' + max + (n > max ? ' (too long: cannot save)' : '');
  out.style.color = n > max ? '#fca5a5' : (n > max * 0.9 ? '#fcd34d' : '#9ca3af');
  out.setAttribute('data-over', n > max ? 'true' : 'false');
};
H.relatedChips = function () {
  var i, h = '', r;
  for (i = 0; i < H.pendingRelated.length; i++) {
    r = H.htmlEsc(H.pendingRelated[i]);
    h += '<span class="fh-chip fh-chip-link" data-a="linked-chip"><span class="fh-chip-label">Follow-up to ' + r + '</span><button type="button" class="fh-btn" style="padding:0 4px;flex-shrink:0" data-a="unrelate" data-rel="' + r + '">x</button></span>';
  }
  return h;
};
/* Composer chips for the traces already attached to the observation being edited (one removable chip each). */
H.traceChips = function (trs) {
  var i, h = '', r;
  for (i = 0; i < trs.length; i++) {
    r = H.htmlEsc(trs[i].recording_id);
    h += '<span class="fh-chip" data-a="trace-chip" title="' + r + '"><span class="fh-chip-label">Trace: ' + r + ' (' + (trs[i].count || 0) + ')</span><button type="button" class="fh-btn" style="padding:0 4px;flex-shrink:0" data-a="remove-trace" data-rid="' + r + '">x</button></span>';
  }
  return h;
};
/* Sequential `remove_trace` PATCHes; resolves null when all succeed, else the first failed response. */
H.removeTraces = function (id, rids) {
  var chain = Promise.resolve(null);
  rids.forEach(function (rid) {
    chain = chain.then(function (bad) {
      if (bad) return bad;
      return H.patchObservation(id, { remove_trace: rid }).then(function (res) {
        if (res && res.http >= 200 && res.http < 300) { H.removedTraces = H.removedTraces.filter(function (r) { return r !== rid; }); return null; }
        return res || { http: 0, message: 'error' };
      });
    });
  });
  return chain;
};
H.openFollowUp = function (srcId) {
  var p = H.panelEl, card = p && p.querySelector('[data-a=card]'), msg = p && p.querySelector('[data-a=msg]'), id = String(srcId || '').toUpperCase();
  if (!p || !/^OBS-\d+$/.test(id)) return false;
  if (H.editingId) {
    if (H.updateUi) H.updateUi('Finish or cancel editing ' + H.editingId + ' before starting a linked follow-up', true);
    return false;
  }
  if (!H.panelOpen) {
    /* A previously closed draft must not leak its links or auto-prefill into a fresh Link New. */
    H.pendingRelated = [];
    if (msg && H.followPrefill && msg.value === H.followPrefill) msg.value = '';
    H.followPrefill = '';
  }
  if (H.pendingRelated.indexOf(id) < 0) H.pendingRelated.push(id);
  H.panelOpen = true;
  if (card) card.hidden = false;
  if (msg && !String(msg.value || '').replace(/\s+/g, '')) { H.followPrefill = 'Follow-up to ' + id + ': '; msg.value = H.followPrefill; }
  if (msg && msg.focus) msg.focus();
  if (H.toggleDrawer) H.toggleDrawer(false);
  if (H.updateUi) H.updateUi('Linked follow-up to ' + id);
  return true;
};
/* OBS-102: exact OBS-NNN typed into rel-input resolves even when closed (suggestions stay active-only). */
H.exactPreview = function (id) {
  var key = String(id || '').replace(/^\s+|\s+$/g, '').toUpperCase();
  if (!/^OBS-\d+$/.test(key)) return Promise.resolve(null);
  return H.getObservation(key).then(function (res) {
    if (!res || res.http < 200 || res.http >= 300 || !res.id) return null;
    return { id: res.id, status: res.status, message: String(res.message || '').replace(/\s+/g, ' ').slice(0, 80) };
  }, function () { return null; });
};
function legacyCopy(text) {
  var ta = doc.createElement('textarea'), ok = false;
  ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
  (doc.body || doc.documentElement).appendChild(ta);
  if (ta.select) ta.select();
  try { ok = !!(doc.execCommand && doc.execCommand('copy')); } catch (e) { ok = false; }
  if (ta.parentNode) ta.parentNode.removeChild(ta);
  return ok;
}
H.copyText = function (text) {
  var nav = win.navigator;
  if (nav && nav.clipboard && nav.clipboard.writeText) {
    /* Permission-denied / unfocused-document rejections fall back to execCommand('copy'). */
    return nav.clipboard.writeText(text).then(function () { return true; }, function () { return legacyCopy(text); });
  }
  return Promise.resolve(legacyCopy(text));
};
H.attachDrag = function (p) {
  var drag = null;
  function onMove(e) {
    if (!drag || (drag.id !== undefined && e.pointerId !== undefined && e.pointerId !== drag.id)) return;
    var vw = win.innerWidth || (doc.documentElement && doc.documentElement.clientWidth) || 1280;
    var vh = win.innerHeight || (doc.documentElement && doc.documentElement.clientHeight) || 720;
    var nx = Math.min(Math.max(0, vw - Math.min(drag.w, vw)), Math.max(0, drag.ox + ((e.clientX || 0) - drag.sx)));
    var ny = Math.min(Math.max(0, vh - Math.min(drag.h, vh)), Math.max(0, drag.oy + ((e.clientY || 0) - drag.sy)));
    p.style.left = Math.round(nx) + 'px'; p.style.top = Math.round(ny) + 'px'; p.style.right = 'auto'; p.style.bottom = 'auto';
  }
  function onUp(e) {
    if (!drag || (drag.id !== undefined && e && e.pointerId !== undefined && e.pointerId !== drag.id)) return;
    if (drag.cap && drag.cap.releasePointerCapture && drag.id !== undefined) { try { drag.cap.releasePointerCapture(drag.id); } catch (err) { /* ignore */ } }
    drag = null;
  }
  p.addEventListener('pointerdown', function (e) {
    var t = e.target, h = t && t.closest ? t.closest('[data-a="title"],[data-a="card-head"]') : null;
    if (!h || (t && t.tagName && /^(SELECT|OPTION|BUTTON|INPUT|TEXTAREA)$/i.test(t.tagName)) || (e.button !== undefined && e.button !== 0)) return;
    var r = p.getBoundingClientRect ? p.getBoundingClientRect() : { left: 0, top: 0, width: 320, height: 180 };
    drag = { id: e.pointerId, sx: e.clientX || 0, sy: e.clientY || 0, ox: typeof r.left === 'number' ? r.left : (r.x || 0), oy: typeof r.top === 'number' ? r.top : (r.y || 0), w: r.width || 320, h: r.height || 180, cap: h };
    if (h.setPointerCapture && e.pointerId !== undefined) { try { h.setPointerCapture(e.pointerId); } catch (err) { /* ignore */ } }
    if (e.preventDefault) e.preventDefault();
  });
  p.addEventListener('pointermove', onMove); p.addEventListener('pointerup', onUp); p.addEventListener('pointercancel', onUp);
  if (win.addEventListener) { win.addEventListener('pointermove', onMove); win.addEventListener('pointerup', onUp); win.addEventListener('pointercancel', onUp); }
};
