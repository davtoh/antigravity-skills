/* Options page: saves the store address and token, then asks the store for one row to prove both work. */
'use strict';
(function () {
  var store = document.getElementById('store'), token = document.getElementById('token'), status = document.getElementById('status');
  async function test(origin, secret) {
    var r;
    try {
      r = await fetch(origin + FHUD.API + '/observations?limit=1', { headers: FHUD.headers(secret, { 'X-Diagnostics-Client': 'hud' }), credentials: 'omit', redirect: 'error' });
    } catch (e) { return 'Saved, but nothing answered at ' + origin + '. Is the store running?'; }
    if (r.status === 401) return 'Saved, but the store refused the token.';
    if (!r.ok) return 'Saved, but the store answered ' + r.status + '. Is it started with FRONTIER_DEBUG_OBSERVATIONS=1?';
    return 'Saved. The store answered. Open a page and click the toolbar icon.';
  }
  document.getElementById('form').addEventListener('submit', async function (e) {
    e.preventDefault();
    try {
      var origin = FHUD.storeOrigin(store.value), secret = token.value.trim();
      await FHUD.save(origin, secret);
      store.value = origin;
      status.textContent = 'Testing...';
      status.textContent = await test(origin, secret);
    } catch (err) { status.textContent = err.message; }
  });
  FHUD.load().then(function (s) { store.value = s.store; token.value = s.token; });
})();
