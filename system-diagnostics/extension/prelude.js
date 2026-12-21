/* Isolated world, before the HUD bundle: its only network call, win.fetch, goes through the service worker. The page keeps its own fetch. */
(function (win) {
  'use strict';
  if (win.__FRONTIER_HUD__) return;
  function fail(text) { var e = new TypeError(text); e.fromExtension = true; return e; }
  win.fetch = function (url, opts) {
    var o = opts || {}, sent;
    try {
      sent = chrome.runtime.sendMessage({ type: 'store', url: String(url), method: o.method || 'GET', headers: o.headers || {}, body: o.body });
    } catch (e) { return Promise.reject(fail('The extension was updated: reload this page')); }
    return sent.then(function (r) {
      if (!r || r.error) throw fail((r && r.error) || 'The extension did not answer: reload this page');
      return new Response(r.status === 204 ? null : r.body, { status: r.status });
    });
  };
})(window);
