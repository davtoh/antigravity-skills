/* Isolated world, after the HUD bundle: joins Record to the main-world tap (tap_main.js) and shows or hides the HUD.
   Tap events come through the page's DOM, so the page could forge them: only known types and fields get into the timeline. */
(function (win) {
  'use strict';
  var H = win.__FRONTIER_HUD__, doc = win.document;
  if (!H || win.__FHUD_BRIDGE__) return;
  win.__FHUD_BRIDGE__ = true;
  var EXTRA = { fetch: { method: 'string', status: 'number', ms: 'number', reason: 'string' }, console: { level: 'string' }, error: {}, nav: {} };

  function control(cmd) { doc.dispatchEvent(new CustomEvent('__fhud_tap_control', { detail: JSON.stringify(cmd) })); }
  doc.addEventListener('__fhud_tap', function (e) {
    var d, allowed, out = {}, k;
    if (!H.isRecording()) return;
    try { d = JSON.parse(e.detail); } catch (err) { return; }
    if (!d || typeof d !== 'object' || !Object.prototype.hasOwnProperty.call(EXTRA, d.type)) return;
    allowed = EXTRA[d.type];
    for (k in allowed) if (d.extra && typeof d.extra[k] === allowed[k]) out[k] = allowed[k] === 'string' ? d.extra[k].slice(0, 20) : d.extra[k];
    H.log(d.type, d.target, out);
  });

  function clicksOnly(id, why) {
    if (H.recordingId === id) H.updateUi('Recording clicks and timing only, the page cannot be read: ' + why, true);
  }
  function startTap(id) {
    var asked;
    try { asked = chrome.runtime.sendMessage({ type: 'tap' }); } catch (e) { clicksOnly(id, 'the extension was updated, reload this page'); return; }
    asked.then(function (r) {
      if (!r || r.error) { clicksOnly(id, (r && r.error) || 'no answer'); return; }
      if (H.recordingId !== id) { if (!H.isRecording()) control({ cmd: 'stop' }); return; } /* stopped while it loaded */
      control({ cmd: 'start', rid: id, verbose: !!(H.recSnap && H.recSnap.console && H.recSnap.verbose) });
    }, function (e) { clicksOnly(id, e.message); });
  }
  var baseRecord = H.record, baseStop = H.stop, basePerf = H.perfSnapshot, baseUnreachable = H.unreachableText;
  H.record = function () {
    var fresh = !H.isRecording(), id = baseRecord.apply(this, arguments);
    if (fresh) startTap(id);
    return id;
  };
  H.stop = function () {
    if (H.isRecording()) control({ cmd: 'stop' });
    return baseStop.apply(this, arguments);
  };
  /* The Perf Monitor wraps this world's fetch, XHR and WebSocket, which the page never uses: unknown, not zero. */
  H.perfSnapshot = function () {
    return Object.assign(basePerf.apply(this, arguments), { fetch_count: null, xhr_count: null, ws_msg_rate: null, ws_msg_count: null });
  };
  /* The bundle's text blames CORS and the page's policy; here the service worker already said what went wrong. */
  H.unreachableText = function (err) {
    return err && err.fromExtension ? 'Failed to load observations: ' + err.message : baseUnreachable.apply(this, arguments);
  };

  chrome.runtime.onMessage.addListener(function (m) {
    if (m.type === 'show') H.panelEl.style.display = '';
    if (m.type === 'say') H.updateUi(m.text, true);
    if (m.type === 'hide') {
      if (H.isPicking()) H.exitPick();
      if (H.isRecording()) H.stop(); /* the trace stays attached to the open dialog */
      H.panelEl.style.display = 'none';
    }
  });
  if (H.isRecording && H.isRecording() && H.recordingId) startTap(H.recordingId);
})(window);
