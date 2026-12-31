/* Frontier debug HUD: manual image uploads via file picker, Ctrl+V paste, and drag-and-drop (OBS-179-1).
   Shared bundle scope; loads after hud_attach.js; strict ES5. */
var MA_IMG_RE = /^image\/(png|jpeg|jpg|webp|gif)$/i;
var MA_IMG_EXT_RE = /\.(png|jpe?g|webp|gif)$/i;
var MA_MAX_BYTES = 5 * 1024 * 1024;
var MA_MAX_NAME = 120;
var MA_MAX_PENDING = 10;
var MA_ACCEPT = 'image/png,image/jpeg,image/webp,image/gif';

H.manualFileTarget = null;
H.manualAttachExtra = null; /* Milestone 2 hook for generic non-image attachments */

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
function maFileList(raw) {
  var out = [], i;
  if (!raw) return out;
  for (i = 0; i < raw.length; i++) if (raw[i]) out.push(raw[i]);
  return out;
}
function maClipboardFiles(e) {
  var cd = e && e.clipboardData, out = [], i, item, f;
  if (!cd) return out;
  if (cd.items && cd.items.length) {
    for (i = 0; i < cd.items.length; i++) {
      item = cd.items[i];
      if (item && item.kind === 'file' && item.getAsFile) {
        f = item.getAsFile();
        if (f) out.push(f);
      }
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
function maDropZone(target) {
  if (!target || !target.closest) return null;
  return target.closest('[data-obs-id], [data-a="card"]');
}
function maClearDrop(p) {
  var els = p && p.querySelectorAll ? p.querySelectorAll('.fh-drop-active') : [], i;
  for (i = 0; i < els.length; i++) els[i].classList.remove('fh-drop-active');
}
function maShotFromFile(file, dataUrl) {
  return {
    png: dataUrl,
    image: dataUrl,
    tier: 1,
    origin: 'manual',
    filename: maCleanName(file.name || 'pasted-image.png'),
    dpr: win.devicePixelRatio || 1,
    failures: [],
    tag: 'upload',
    rect: null,
    size: null
  };
}
function maProcessOne(file, targetId, acc) {
  var name = maCleanName(file.name || 'pasted-image.png');
  if (typeof file.size === 'number' && file.size > MA_MAX_BYTES) {
    acc.rejected.push(name + ' exceeds 5 MiB limit');
    return Promise.resolve();
  }
  if (!maIsImage(file)) {
    if (typeof H.manualAttachExtra === 'function') {
      return Promise.resolve(H.manualAttachExtra(file, targetId, acc));
    }
    acc.rejected.push(name + ': unsupported type (PNG, JPEG, WebP, GIF only)');
    return Promise.resolve();
  }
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
  if (acc.added) parts.push('Queued ' + acc.added + ' image' + (acc.added === 1 ? '' : 's') + ' (uploads when you Log)');
  if (acc.uploaded) parts.push('Uploaded ' + acc.uploaded + ' image' + (acc.uploaded === 1 ? '' : 's') + ' to ' + targetId);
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
function maWire(p) {
  var input = doc.createElement('input');
  input.type = 'file';
  input.setAttribute('data-a', 'att-file');
  input.setAttribute('accept', MA_ACCEPT);
  input.multiple = true;
  input.hidden = true;
  if (p.appendChild) p.appendChild(input);

  input.addEventListener('change', function () {
    var target = H.manualFileTarget !== null ? H.manualFileTarget : (H.editingId || null);
    var files = maFileList(input.files);
    input.value = '';
    H.manualFileTarget = null;
    if (files.length) H.manualUploadFiles(files, target);
  });
  p.addEventListener('click', function (e) {
    var btn = e.target && e.target.closest ? e.target.closest('[data-da="attach-file"]') : null;
    if (!btn) return;
    H.openManualPicker(btn.getAttribute('data-id'));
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
    e.preventDefault();
    zone.classList.add('fh-drop-active');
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
