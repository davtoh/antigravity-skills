/* Service worker: turns the HUD on per tab, relays its requests to the store and adds the token, which no page or content script sees. */
'use strict';
importScripts('settings.js');
chrome.storage.local.setAccessLevel({ accessLevel: 'TRUSTED_CONTEXTS' });

var METHODS = ['GET', 'POST', 'PATCH', 'DELETE'], PASS_HEADERS = ['Content-Type', 'X-Diagnostics-Client'];
var TITLE_ON = 'Frontier HUD is on in this tab: click to hide it', TITLE_OFF = 'Frontier HUD: click to turn on in this tab';

function errText(e) { return String((e && e.message) || e); }
function tabKey(id) { return 'tab:' + id; } /* one key per tab, so two tabs changing at once cannot overwrite each other */
async function isOn(id) { return !!(await chrome.storage.session.get(tabKey(id)))[tabKey(id)]; }
async function mark(id, on, title) {
  if (on) await chrome.storage.session.set({ [tabKey(id)]: true }); else await chrome.storage.session.remove(tabKey(id));
  try {
    await chrome.action.setBadgeText({ tabId: id, text: on ? 'on' : (title ? '!' : '') });
    await chrome.action.setTitle({ tabId: id, title: title || (on ? TITLE_ON : TITLE_OFF) });
  } catch (e) { /* the tab closed meanwhile */ }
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
  if (!res[0].result) throw new Error('This page already has its own HUD');
  await chrome.scripting.executeScript({ target: target, files: ['prelude.js', 'hud.js', 'bridge.js'] });
}
async function turnOn(id) {
  var s = await FHUD.load();
  if (!s.store) { await chrome.runtime.openOptionsPage(); return; }
  try {
    await inject(id, s.store);
    await chrome.tabs.sendMessage(id, { type: 'show' });
    await mark(id, true);
  } catch (e) { await mark(id, false, 'Frontier HUD could not start here: ' + errText(e)); }
}
async function toggle(id) {
  if (!(await isOn(id))) return turnOn(id);
  try { await chrome.tabs.sendMessage(id, { type: 'hide' }); } catch (e) { /* page still loading: nothing to hide */ }
  await mark(id, false);
}

chrome.action.onClicked.addListener(function (tab) { return toggle(tab.id); });
/* activeTab lasts while the tab stays on one site, so a reload keeps the HUD; on another site injecting fails and the badge asks for a click. */
chrome.tabs.onUpdated.addListener(async function (id, info) {
  if (info.status === 'complete' && await isOn(id)) await turnOn(id);
});
chrome.tabs.onRemoved.addListener(function (id) { chrome.storage.session.remove(tabKey(id)); });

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
