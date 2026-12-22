/* Main world, while Record is on. Built after hud_core.js and hud_recorder.js in one closure (observation_extension.tap_bundle), so what a
   request event holds and which requests get X-Debug-Recording-Id is the HUD's own code. Puts the page's functions back on stop.
   Not here: clicks, popstate and hashchange, which the isolated world already sees (listening twice would record them twice). */
(function () {
  var live = false;
  H.log = function (type, target, extra) {
    if (!live) return;
    doc.dispatchEvent(new win.CustomEvent('__fhud_tap', { detail: JSON.stringify({ type: type, target: String(target || '').slice(0, 200), extra: extra || {} }) }));
  };
  function start(cmd) {
    if (live || !/^rec-[0-9a-f]+$/.test(String(cmd.rid))) return;
    H.recordingId = cmd.rid; H.recSnap = { console: true, verbose: !!cmd.verbose }; H.window = {};
    rec.on = true; live = true;
    win.addEventListener('error', errLog); win.addEventListener('unhandledrejection', rejectLog);
    wrapFetch(); wrapXhr(); wrapConsole(); wrapHistory();
  }
  function onControl(e) {
    var cmd;
    try { cmd = JSON.parse(e.detail); } catch (err) { return; }
    if (cmd && cmd.cmd === 'start') start(cmd);
    else if (cmd && cmd.cmd === 'stop') { live = false; doc.removeEventListener('__fhud_tap_control', onControl); H.stop(); }
  }
  doc.addEventListener('__fhud_tap_control', onControl);
})();
