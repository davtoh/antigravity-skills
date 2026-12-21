/* Store address and token, shared by the service worker and the options page. Content scripts cannot read them (see sw.js). */
'use strict';
var FHUD = {
  API: '/api/diagnostics',
  TOKEN_HEADER: 'X-Frontier-Obs-Token',
  /* "http://127.0.0.1:9000[/api/diagnostics/observation]" -> its origin. Throws with a reason the options page shows as is. */
  storeOrigin: function (text) {
    var u;
    try { u = new URL(String(text || '').trim()); } catch (e) { throw new Error('Enter a full address, for example http://127.0.0.1:9000'); }
    if (u.protocol !== 'http:' || (u.hostname !== '127.0.0.1' && u.hostname !== 'localhost')) {
      throw new Error('The store must be on this machine: http://127.0.0.1:<port> or http://localhost:<port>');
    }
    return u.origin;
  },
  load: function () { return chrome.storage.local.get({ store: '', token: '' }); },
  save: function (store, token) { return chrome.storage.local.set({ store: store, token: token }); },
  headers: function (token, extra) {
    var h = Object.assign({}, extra);
    if (token) h[FHUD.TOKEN_HEADER] = token;
    return h;
  }
};
