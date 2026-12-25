/* Service worker: turns the HUD on per tab, relays its requests to the store and adds the token, which no page or content script sees. */
'use strict';
importScripts('settings.js');
chrome.storage.local.setAccessLevel({ accessLevel: 'TRUSTED_CONTEXTS' });

var METHODS = ['GET', 'POST', 'PATCH', 'DELETE'], PASS_HEADERS = ['Content-Type', 'X-Diagnostics-Client'];
var TITLE_ON = 'Frontier HUD is on in this tab: click to hide it', TITLE_OFF = 'Frontier HUD: click to turn on in this tab';
var LOADING = '\u2026', TITLE_LOADING = 'Frontier HUD is loading in this tab';
var LOST = 'lost', TITLE_LOST = 'Frontier HUD was turned off when the extension reloaded: reload this page, then click to turn it on';

function errText(e) { return String((e && e.message) || e); }
function tabKey(id) { return 'tab:' + id; } /* one key per tab, so two tabs changing at once cannot overwrite each other */
/* Session: true while on, LOST after an extension reload. Local: a copy of the key that outlives the reload, which clears session storage. */
async function stateOf(id) { return (await chrome.storage.session.get(tabKey(id)))[tabKey(id)]; }
async function isOn(id) { return (await stateOf(id)) === true; }
async function forget(id) { await chrome.storage.session.remove(tabKey(id)); await chrome.storage.local.remove(tabKey(id)); }
async function show(id, text, title) {
  try {
    await chrome.action.setBadgeText({ tabId: id, text: text });
    await chrome.action.setTitle({ tabId: id, title: title });
  } catch (e) { /* the tab closed meanwhile */ }
}
async function mark(id, on, title) {
  if (on) {
    await chrome.storage.session.set({ [tabKey(id)]: true });
    await chrome.storage.local.set({ [tabKey(id)]: true });
  } else await forget(id);
  await show(id, on ? 'on' : (title ? '!' : ''), title || (on ? TITLE_ON : TITLE_OFF));
}
async function savedTabs() { return Object.keys(await chrome.storage.local.get(null)).filter(function (k) { return k.indexOf('tab:') === 0; }); }
/* The copies stay until a click or the tab closes, so a second reload still shows "off". */
async function markLost() {
  var open = (await chrome.tabs.query({})).map(function (t) { return t.id; });
  await Promise.all((await savedTabs()).map(async function (k) {
    var id = Number(k.slice(4));
    if (open.indexOf(id) === -1) return forget(id);
    await show(id, 'off', TITLE_LOST);
    await chrome.storage.session.set({ [k]: LOST });
  }));
}

/* Runs in the page's isolated world before the bundle. False when the page loaded its own HUD: two would fight over one panel id. */
function configure(endpoint) {
  if (window.__FRONTIER_HUD__) return true;
  if (document.getElementById('__frontier_hud__')) return false;
  window.__FRONTIER_DEBUG__ = true;
  window.__FRONTIER_OBS_ENDPOINT__ = endpoint;
  return true;
}
async function inject(id, store) {
  var target = { tabId: id };
  var res = await chrome.scripting.executeScript({ target: target, func: configure, args: [store + FHUD.API + '/observation'] });
  if (!res[0].result) throw new Error('This page already has its own HUD. If the extension was just reloaded, reload this page and click again');
  await chrome.scripting.executeScript({ target: target, files: ['prelude.js', 'hud.js', 'bridge.js'] });
}
/* OBS-059: what to do when the store's sources build another extension than the loaded one. '' when they match or the store does not say. */
async function staleText(store) {
  var mine = /\(([0-9a-f]{8})\)$/.exec(chrome.runtime.getManifest().version_name || ''), r, theirs;
  try {
    r = await fetch(store + FHUD.API + '/health', { credentials: 'omit', redirect: 'error', cache: 'no-store', signal: AbortSignal.timeout(5000) });
    theirs = (await r.json()).extension_build;
  } catch (e) { return ''; } /* the HUD itself reports a store that is down */
  if (!mine || typeof theirs !== 'string' || !theirs || theirs === mine[1]) return '';
  return 'This extension is not the build the store expects (' + mine[1] + ', expected ' + theirs.slice(0, 8) + '): run "diagnose.py observations extension",' +
    ' press Reload on the extensions page, then reload this tab';
}
async function turnOn(id) {
  var s = await FHUD.load(), stale;
  if (!s.store) { await chrome.runtime.openOptionsPage(); return; }
  await show(id, LOADING, TITLE_LOADING);
  try {
    await inject(id, s.store);
    await chrome.tabs.sendMessage(id, { type: 'show' });
    await mark(id, true);
  } catch (e) { await mark(id, false, 'Frontier HUD could not start here: ' + errText(e)); return; }
  stale = await staleText(s.store);
  try { if (stale) await chrome.tabs.sendMessage(id, { type: 'say', text: stale }); } catch (e) { /* the tab closed or moved on */ }
}
async function toggle(id) {
  if (!(await isOn(id))) return turnOn(id);
  try { await chrome.tabs.sendMessage(id, { type: 'hide' }); } catch (e) { /* page still loading: nothing to hide */ }
  await mark(id, false);
}

chrome.action.onClicked.addListener(function (tab) { return toggle(tab.id); });
/* activeTab lasts while the tab stays on one site, so a reload keeps the HUD; on another site injecting fails and the badge asks for a click. */
chrome.tabs.onUpdated.addListener(async function (id, info) {
  if (!info.status) return;
  var state = await stateOf(id);
  /* Loading a page clears the tab's badge: put it back at once, because a slow page takes long to be complete. */
  if (state === LOST) await show(id, 'off', TITLE_LOST);
  if (state === true) await (info.status === 'complete' ? turnOn(id) : show(id, LOADING, TITLE_LOADING));
});
chrome.tabs.onRemoved.addListener(forget);
/* Reload on the extensions page arrives as "update". A new browser session reuses no tabs, so the copies are dropped. */
chrome.runtime.onInstalled.addListener(function (d) { return d.reason === 'update' ? markLost() : undefined; });
chrome.runtime.onStartup.addListener(async function () { await chrome.storage.local.remove(await savedTabs()); });

async function relay(m) {
  var s = await FHUD.load(), url = new URL(m.url), headers = {};
  if (!s.store || url.origin !== s.store || url.pathname.indexOf(FHUD.API + '/') !== 0) {
    throw new Error('The store address changed: reload this page');
  }
  if (METHODS.indexOf(m.method) === -1) throw new Error('Refused method ' + m.method);
  PASS_HEADERS.forEach(function (k) { if (m.headers && m.headers[k]) headers[k] = String(m.headers[k]); });
  var opts = { method: m.method, headers: FHUD.headers(s.token, headers), credentials: 'omit', redirect: 'error', cache: 'no-store' }, r;
  if (m.body !== undefined) opts.body = m.body;
  try { r = await fetch(url.href, opts); } catch (e) { throw new Error('The store at ' + s.store + ' did not answer: is it running?'); }
  if (r.status === 401) throw new Error('The store refused the token: set it in the extension options (right-click the toolbar icon)');
  return { status: r.status, body: await r.text() };
}
/* Main world, only while Record is on: the page's fetch, console and history cannot be seen from the isolated world. */
async function tap(sender) {
  await chrome.scripting.executeScript({ target: { tabId: sender.tab.id, frameIds: [sender.frameId] }, world: 'MAIN', injectImmediately: true, files: ['tap.js'] });
  return {};
}
chrome.runtime.onMessage.addListener(function (m, sender, reply) {
  var job = m && m.type === 'store' ? relay(m) : (m && m.type === 'tap' && sender.tab ? tap(sender) : null);
  if (!job) return false;
  job.then(reply, function (e) { reply({ error: errText(e) }); });
  return true;
});
