/* Frontier debug HUD: manual image & file attachments via picker, Ctrl+V paste, and drag-drop (OBS-179-1).
   Shared bundle scope; loads after hud_attach.js; strict ES5. */
var MA_IMG_RE = /^image\/(png|jpeg|jpg|webp|gif)$/i;
var MA_IMG_EXT_RE = /\.(png|jpe?g|webp|gif)$/i;
var MA_FILE_EXT_RE = /\.(txt|log|json|csv)$/i;
var MA_MAX_BYTES = 5 * 1024 * 1024;
var MA_MAX_NAME = 120;
var MA_MAX_PENDING = 10;
var MA_ACCEPT = 'image/png,image/jpeg,image/webp,image/gif,.txt,.log,.json,.csv,text/plain,application/json,text/csv';

H.manualFileTarget = null;
H.pendingFiles = [];

function maCleanName(name) {
  var base = String(name || 'image').split(/[\/\\]/).pop() || 'image', dot, ext;
  base = base.replace(/[\x00-\x1f\x7f<>:"|?*]/g, '_').replace(/^\.+/, '');
  if (base.length > MA_MAX_NAME) {
    dot = base.lastIndexOf('.');
    ext = dot > 0 && base.length - dot <= 8 ? base.slice(dot) : '';
    base = base.slice(0, MA_MAX_NAME - ext.length) + ext;
  }
  return base || 'image';
}
function maIsImage(file) {
  var t = file && String(file.type || '');
  if (!file) return false;
  if (MA_IMG_RE.test(t)) return true;
  return (!t || t === 'application/octet-stream') && MA_IMG_EXT_RE.test(String(file.name || ''));
}
function maFmtBytes(n) {
  var v = typeof n === 'number' && n >= 0 ? n : 0;
  if (v < 1024) return v + ' B';
  if (v < 1048576) return (v / 1024).toFixed(1) + ' KB';
  return (v / 1048576).toFixed(1) + ' MB';
}
function maDocUrl(id, n) {
  return H.baseEndpoint + '/observations/' + encodeURIComponent(id) + '/attachment' + (n !== undefined ? '/' + encodeURIComponent(String(n)) : '');
}
function maReadDataUrl(file) {
  return new Promise(function (resolve, reject) {
    var r = new win.FileReader();
    r.onload = function () { resolve(String(r.result || '')); };
    r.onerror = function () { reject(new Error('read_failed')); };
    r.readAsDataURL(file);
  });
}
function maSay(text, isErr, targetId) {
  if (H.updateUi) H.updateUi(text, isErr);
  if (targetId && H.drawerEl && typeof setStatus === 'function') setStatus(H.drawerEl, text);
}
function maRefresh(targetId) {
  if (H.drawerState && H.drawerState.open) H.refreshDrawer(true);
  else if (H.refreshCounts) H.refreshCounts();
  if (targetId && targetId === H.editingId && H.refreshSavedShots) H.refreshSavedShots();
}
function maFileList(raw) { var out = [], i; if (raw) for (i = 0; i < raw.length; i++) if (raw[i]) out.push(raw[i]); return out; }
function maClipboardFiles(e) {
  var cd = e && e.clipboardData, out = [], i, item, f;
  if (!cd) return out;
  if (cd.items && cd.items.length) {
    for (i = 0; i < cd.items.length; i++) {
      item = cd.items[i];
      if (item && item.kind === 'file' && item.getAsFile && (f = item.getAsFile())) out.push(f);
    }
    if (out.length) return out;
  }
  return maFileList(cd.files);
}
function maHasFiles(e) {
  var types = e && e.dataTransfer && e.dataTransfer.types, i;
  if (!types) return false;
  if (types.indexOf) return types.indexOf('Files') >= 0;
  for (i = 0; i < types.length; i++) if (types[i] === 'Files') return true;
  return false;
}
function maDropZone(target) { return target && target.closest ? target.closest('[data-obs-id], [data-a="card"]') : null; }
function maClearDrop(p) {
  var els = p && p.querySelectorAll ? p.querySelectorAll('.fh-drop-active') : [], i;
  for (i = 0; i < els.length; i++) els[i].classList.remove('fh-drop-active');
}
function maShotFromFile(file, dataUrl) {
  return { png: dataUrl, image: dataUrl, tier: 1, origin: 'manual', filename: maCleanName(file.name || 'pasted-image.png'),
    dpr: win.devicePixelRatio || 1, failures: [], tag: 'upload', rect: null, size: null };
}
function maUploadDoc(id, item) { return H.req(maDocUrl(id), 'POST', { filename: item.filename, data_url: item.data_url, origin: 'manual' }); }
H.manualAttachExtra = function (file, targetId, acc) {
  var name = maCleanName(file.name || 'attachment.txt');
  if (!MA_FILE_EXT_RE.test(name)) { acc.rejected.push(name + ': unsupported type (PNG, JPEG, WebP, GIF, TXT, LOG, JSON, CSV only)'); return Promise.resolve(); }
  return maReadDataUrl(file).then(function (dataUrl) {
    var item = { filename: name, data_url: dataUrl, bytes: typeof file.size === 'number' ? file.size : 0, origin: 'manual' };
    if (!targetId) { H.pendingFiles = H.pendingFiles.concat([item]).slice(-MA_MAX_PENDING); acc.added++; return; }
    return maUploadDoc(targetId, item).then(function (r) {
      if (r && r.http === 201) acc.uploaded++;
      else acc.rejected.push(name + ' upload failed (' + ((r && r.http) || '?') + '): ' + ((r && r.message) || 'error'));
    });
  }, function () { acc.rejected.push(name + ': could not read file'); });
};
H.pendingFileChips = function () {
  return (H.pendingFiles || []).map(function (f, i) {
    var lbl = f.filename + ' (' + maFmtBytes(f.bytes) + ')';
    return '<span class="fh-chip" data-a="pending-file" title="Uploads when you Log">' +
      '<span class="fh-chip" style="padding:0 4px;flex-shrink:0">FILE</span>' +
      '<span class="fh-chip-label">' + H.htmlEsc(lbl) + '</span>' +
      '<button type="button" class="fh-btn" style="padding:0 4px;flex-shrink:0" title="Remove this file" data-a="att-file-drop" data-idx="' + i + '">x</button></span>';
  }).join('');
};
H.renderAttachments = function (it, open) {
  var list = Array.isArray(it && it.attachments) ? it.attachments : [], idEsc = H.htmlEsc((it && it.id) || ''), i, a, n, lbl, h = '';
  if (!list.length) return '';
  h += '<div class="fh-chips" data-da="attachments">';
  for (i = 0; i < list.length; i++) {
    a = list[i]; n = H.htmlEsc(String(a.n));
    lbl = String(a.filename || a.path || ('file-' + a.n)) + ' (' + maFmtBytes(a.bytes) + ')';
    h += '<span class="fh-chip" data-da="att-chip" data-n="' + n + '" title="' + H.htmlEsc(lbl) + '">' +
      '<span class="fh-chip" style="padding:0 4px;flex-shrink:0">FILE</span>' +
      '<span class="fh-chip-label" data-da="att-open" data-id="' + idEsc + '" data-n="' + n + '" role="button" tabindex="0">' + H.htmlEsc(lbl) + '</span>' +
      (open ? '<button type="button" class="fh-btn" style="padding:0 4px;flex-shrink:0" data-da="att-del" data-id="' + idEsc + '" data-n="' + n + '" title="Delete attachment">x</button>' : '') +
      '</span>';
  }
  return h + '</div>';
};
function maDownloadDoc(id, n) {
  return H.req(maDocUrl(id, n), 'GET').then(function (r) {
    var bin, arr, i, blob, url, a;
    if (!r || r.http !== 200 || !r.data) { maSay('Download failed (' + ((r && r.http) || '?') + '): ' + ((r && r.message) || 'error'), true, id); return; }
    if (!win.atob || !win.Blob || !win.URL || !win.URL.createObjectURL) { maSay('Downloaded ' + (r.filename || 'file'), false, id); return; }
    bin = win.atob(r.data); arr = new win.Uint8Array(bin.length);
    for (i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
    blob = new win.Blob([arr], { type: r.type || 'application/octet-stream' });
    url = win.URL.createObjectURL(blob); a = doc.createElement('a');
    a.href = url; a.download = maCleanName(r.filename || 'attachment');
    if (doc.body && doc.body.appendChild) doc.body.appendChild(a);
    if (a.click) a.click();
    if (a.parentNode && a.parentNode.removeChild) a.parentNode.removeChild(a);
    win.setTimeout(function () { if (win.URL.revokeObjectURL) win.URL.revokeObjectURL(url); }, 0);
  });
}
function maDeleteDoc(id, n) {
  return H.req(maDocUrl(id, n), 'DELETE').then(function (r) {
    if (!r || r.http !== 200) { maSay('Delete failed (' + ((r && r.http) || '?') + ')', true, id); return; }
    maRefresh(id); maSay('Deleted attachment from ' + id, false, id);
  });
}
function maProcessOne(file, targetId, acc) {
  var name = maCleanName(file.name || 'pasted-image.png');
  if (typeof file.size === 'number' && file.size > MA_MAX_BYTES) {
    acc.rejected.push(name + ' exceeds 5 MiB limit');
    return Promise.resolve();
  }
  if (!maIsImage(file)) return Promise.resolve(H.manualAttachExtra(file, targetId, acc));
  return maReadDataUrl(file).then(function (dataUrl) {
    var shot = maShotFromFile(file, dataUrl);
    if (!targetId) {
      H.pendingShots = H.pendingShots.concat([shot]).slice(-MA_MAX_PENDING);
      acc.added++;
      return;
    }
    return H.uploadShots(targetId, [shot]).then(function (r) {
      if (r && r.http === 201) acc.uploaded++;
      else acc.rejected.push(name + ' upload failed (' + ((r && r.http) || '?') + '): ' + ((r && r.message) || 'error'));
    });
  }, function () {
    acc.rejected.push(name + ': could not read file');
  });
}
function maSummaryText(acc, targetId) {
  var parts = [];
  if (acc.added) parts.push('Queued ' + acc.added + ' file' + (acc.added === 1 ? '' : 's') + ' (uploads when you Log)');
  if (acc.uploaded) parts.push('Uploaded ' + acc.uploaded + ' file' + (acc.uploaded === 1 ? '' : 's') + ' to ' + targetId);
  if (acc.rejected.length) parts.push(acc.rejected.join('; '));
  return parts.join('. ');
}
H.manualUploadFiles = function (rawFiles, targetId) {
  var files = maFileList(rawFiles), dest = targetId || null;
  var acc = { added: 0, uploaded: 0, rejected: [] };
  if (!files.length) return Promise.resolve({ added: 0, uploaded: 0, rejected: [], message: '' });
  return files.reduce(function (p, f) {
    return p.then(function () { return maProcessOne(f, dest, acc); });
  }, Promise.resolve()).then(function () {
    var msg = maSummaryText(acc, dest), err = acc.rejected.length > 0 && !acc.added && !acc.uploaded;
    if (acc.added && H.renderPendingShots) H.renderPendingShots();
    if (acc.uploaded) maRefresh(dest);
    if (msg) maSay(msg, err, dest);
    return { added: acc.added, uploaded: acc.uploaded, rejected: acc.rejected, message: msg };
  });
};
H.openManualPicker = function (targetId) {
  var input = H.panelEl && H.panelEl.querySelector ? H.panelEl.querySelector('[data-a=att-file]') : null;
  H.manualFileTarget = targetId || null;
  if (!input) return false;
  input.value = '';
  if (input.click) input.click();
  return true;
};
H.uploadPendingFiles = function (id, files) {
  var bad = null;
  return files.reduce(function (p, item) {
    return p.then(function () { return maUploadDoc(id, item); }).then(function (r) {
      if ((!r || r.http !== 201) && !bad) bad = r || { http: 0, message: 'error' };
    }, function (e) { if (!bad) bad = { http: 0, message: (e && e.message) || 'error' }; });
  }, Promise.resolve()).then(function () {
    return bad ? { http: bad.http || 0, message: bad.message || 'error', count: files.length } : { http: 201, count: files.length };
  });
};
var maBaseRenderPending = H.renderPendingShots;
if (typeof maBaseRenderPending === 'function') {
  H.renderPendingShots = function () {
    var box;
    maBaseRenderPending();
    box = H.panelEl && H.panelEl.querySelector && H.panelEl.querySelector('[data-a=pending-shots]');
    if (box && H.pendingFiles.length) box.innerHTML += H.pendingFileChips();
  };
}
var maBaseLog = H.logObservation;
if (typeof maBaseLog === 'function') {
  H.logObservation = function (kind, message) {
    var creating = !H.editingId, nf = H.pendingFiles.length, bare = !String(message || '').replace(/\s+/g, '');
    if (creating && nf && bare && !H.pendingShots.length && !H.activePicks().length && !(H.allPendingTraces && H.allPendingTraces().length)) {
      message = '[files] ' + nf + ' attachment' + (nf === 1 ? '' : 's');
    }
    return maBaseLog(kind, message).then(function (res) {
      var files = H.pendingFiles, id = res && res.id, ok = res && res.http >= 200 && res.http < 300;
      if (!creating || !files.length || !id || !ok) return res;
      H.pendingFiles = [];
      if (H.renderPendingShots) H.renderPendingShots();
      return H.uploadPendingFiles(id, files).then(function (r) {
        var good = r && r.http === 201;
        maSay(good ? 'Saved ' + id + ' with ' + r.count + ' attachment' + (r.count === 1 ? '' : 's') : 'Saved ' + id + ', attachment upload failed (' + ((r && r.http) || '?') + '): ' + ((r && r.message) || 'error'), !good, id);
        maRefresh(id);
        return res;
      });
    });
  };
}
function maWire(p) {
  var input = doc.createElement('input');
  input.type = 'file'; input.setAttribute('data-a', 'att-file'); input.setAttribute('accept', MA_ACCEPT);
  input.multiple = true; input.hidden = true;
  if (p.appendChild) p.appendChild(input);
  input.addEventListener('change', function () {
    var target = H.manualFileTarget !== null ? H.manualFileTarget : (H.editingId || null), files = maFileList(input.files);
    input.value = ''; H.manualFileTarget = null;
    if (files.length) H.manualUploadFiles(files, target);
  });
  p.addEventListener('click', function (e) {
    var t = e.target, btn = t && t.closest ? t.closest('[data-da="attach-file"],[data-da="att-open"],[data-da="att-del"],[data-a="att-file-drop"]') : null, da;
    if (!btn) return;
    da = btn.getAttribute('data-da');
    if (da === 'attach-file') H.openManualPicker(btn.getAttribute('data-id'));
    else if (da === 'att-open') maDownloadDoc(btn.getAttribute('data-id'), btn.getAttribute('data-n'));
    else if (da === 'att-del') maDeleteDoc(btn.getAttribute('data-id'), btn.getAttribute('data-n'));
    else if (btn.getAttribute('data-a') === 'att-file-drop') { H.pendingFiles.splice(parseInt(btn.getAttribute('data-idx'), 10), 1); if (H.renderPendingShots) H.renderPendingShots(); maSay('Removed pending file'); }
  });
  p.addEventListener('paste', function (e) {
    var files = maClipboardFiles(e), card, targetId;
    if (!files.length) return; /* plain-text paste in <textarea> proceeds untouched */
    e.preventDefault();
    card = e.target && e.target.closest ? e.target.closest('[data-obs-id]') : null;
    targetId = (card && card.getAttribute('data-obs-id')) || H.editingId || null;
    H.manualUploadFiles(files, targetId);
  });
  p.addEventListener('dragenter', function (e) {
    var zone = maHasFiles(e) ? maDropZone(e.target) : null;
    if (!zone) return;
    e.preventDefault(); zone.classList.add('fh-drop-active');
  });
  p.addEventListener('dragover', function (e) {
    var zone = maHasFiles(e) ? maDropZone(e.target) : null;
    if (!zone) return;
    e.preventDefault();
    if (e.dataTransfer) e.dataTransfer.dropEffect = 'copy';
    zone.classList.add('fh-drop-active');
  });
  p.addEventListener('dragleave', function (e) {
    var zone = maDropZone(e.target);
    if (zone && (!e.relatedTarget || !zone.contains(e.relatedTarget))) zone.classList.remove('fh-drop-active');
  });
  p.addEventListener('drop', function (e) {
    var zone = maDropZone(e.target), files = e.dataTransfer ? maFileList(e.dataTransfer.files) : [], targetId;
    maClearDrop(p);
    if (zone && zone.classList) zone.classList.remove('fh-drop-active');
    if (!zone || !files.length) return;
    e.preventDefault();
    targetId = (zone.getAttribute && zone.getAttribute('data-obs-id')) || H.editingId || null;
    H.manualUploadFiles(files, targetId);
  });
}
var maBaseBuild = H.buildPanel;
H.buildPanel = function () { var p = maBaseBuild(); maWire(p); return p; };
