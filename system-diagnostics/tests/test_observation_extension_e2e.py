"""The built extension in a real headless browser: strict pages, activation, the store relay and its options page."""

import base64
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _extension_page as fixture  # noqa: E402
import observation_store as store  # noqa: E402
from _cdp_page import stop_servers  # noqa: E402
from _cdp_pipe import wait_for  # noqa: E402
from _extension_page import HUD, PageHandler  # noqa: E402
from test_observation_hud_capture_look import FONT, _lines, _rows  # noqa: E402


class ExtensionHudTests(fixture.ExtensionCase):
    def test_saves_on_a_strict_page_and_leaks_nothing_to_it(self):
        page, tab = self.open_with_hud()
        self.assertEqual(self.badge(tab)[0], "on")
        self.assertEqual(self.browser.js(page, f"getComputedStyle({HUD}).position"), "fixed")
        saved = self.hud(page, "H.pick(); document.getElementById('target').click(); return H.logObservation('note', 'from the extension');")
        self.assertEqual(saved.get("http"), 201, saved)
        entry = store.get_observation(self.ws, saved["id"])
        self.assertEqual((entry["selector"], entry["message"]), ("#target", "from the extension"))
        leaked = self.browser.js(page, "Object.getOwnPropertyNames(window).filter(k => /FRONTIER|FHUD|fhud/.test(k))")
        self.assertEqual(leaked, [])
        self.assertEqual(self.browser.js(page, "(() => { try { document.createElement('b').innerHTML = 'x'; return 'allowed'; } catch (e) { return e.name; } })()"), "TypeError")
        self.assertEqual(self.browser.js(page, f"fetch('{self.store_url}/api/diagnostics/health').then(() => 'allowed', () => 'blocked')"), "blocked")

    def test_toolbar_click_on_a_site_without_standing_permission(self):
        """The other tests run on 127.0.0.1, which the manifest always allows; a real site has only the click's activeTab grant."""
        port = self.site.rsplit(":", 1)[1]
        page = self.browser.attach(self.browser.send("Target.createTarget", {"url": f"http://one.test:{port}/strict"})["targetId"])
        self.addCleanup(self.browser.send, "Page.close", None, page)
        wait_for(lambda: self.browser.js(page, "document.readyState === 'complete' && location.host.indexOf('one.test') === 0"))
        tabs = self.browser.send("Target.getTargets", {"filter": [{"type": "tab"}]})["targetInfos"]
        tab = next(t["targetId"] for t in tabs if "one.test" in t["url"])
        try:
            self.browser.send("Extensions.triggerAction", {"id": self.ext_id, "targetId": tab})
        except RuntimeError as exc:
            self.skipTest(f"this browser cannot click a toolbar icon over CDP: {exc}")
        wait_for(lambda: self.browser.js(page, f"!!{HUD}"))
        self.browser.js(page, "window.beforeReload = true")
        self.browser.send("Page.reload", session=page)
        wait_for(lambda: self.browser.js(page, f"!window.beforeReload && document.readyState === 'complete' && !!{HUD}"))
        self.browser.send("Page.navigate", {"url": f"http://two.test:{port}/strict"}, page)
        wait_for(lambda: self.sw("chrome.tabs.query({active: true}).then(ts => Promise.all(ts.map(t => chrome.action.getBadgeText({tabId: t.id}))))"
                                 ".then(texts => texts.includes('!'))"))
        self.assertFalse(self.browser.js(page, f"!!{HUD}"), "another site needs its own click")

    def test_content_script_cannot_read_the_token(self):
        page, _ = self.open_with_hud()
        self.assertEqual(self.hud(page, "return chrome.storage.local.get(null).then(() => 'read', () => 'refused');"), "refused")

    def test_relay_refuses_other_addresses(self):
        page, _ = self.open_with_hud()
        for url in (self.site + "/ping", self.store_url + "/other", self.store_url + "/api/diagnostics/../secret"):
            message = json.dumps({"type": "store", "url": url, "method": "GET", "headers": {}})
            said = self.hud(page, f"return chrome.runtime.sendMessage({message}).then(r => r.error || 'sent');")
            self.assertIn("store address changed", said, url)
        self.assertEqual(PageHandler.calls, [])

    def test_store_address_changed_after_the_page_loaded(self):
        page, _ = self.open_with_hud()
        self.configure("http://127.0.0.1:9", self.token)
        said = self.hud(page, "return H.listObservations().then(() => 'sent', e => [e.message, e.fromExtension]);")
        self.assertEqual(said, ["The store address changed: reload this page", True])

    def test_reload_keeps_it_on_and_a_second_click_hides_it(self):
        page, tab = self.open_with_hud()
        self.reload(page, tab)
        self.sw(f"toggle({tab})")
        self.assertEqual(self.browser.js(page, f"{HUD}.style.display"), "none")
        self.sw(f"toggle({tab})")
        self.assertEqual(self.browser.js(page, f"[{HUD}.style.display, document.querySelectorAll('#__frontier_hud__').length]"), ["", 1])
        self.sw(f"toggle({tab})")
        self.browser.js(page, "window.beforeReload = true")
        self.browser.send("Page.reload", session=page)
        wait_for(lambda: self.browser.js(page, "!window.beforeReload && document.readyState === 'complete'"))
        self.browser.js(page, "new Promise(r => setTimeout(r, 500))")
        self.assertFalse(self.browser.js(page, f"!!{HUD}"), "off stays off after a reload")

    def test_page_with_its_own_hud_is_left_alone(self):
        page, tab = self.open_with_hud("/own-hud")
        badge, title = self.badge(tab)
        self.assertEqual(badge, "!")
        self.assertIn("already has its own HUD", title)
        self.assertEqual(self.browser.js(page, "document.querySelectorAll('#__frontier_hud__').length"), 1)

    def test_store_problems_are_named(self):
        page, _ = self.open_with_hud()
        self.configure(self.store_url, "wrong")
        listed = "await H.refreshDrawer(); return H.drawerEl.querySelector('[data-da=dstatus]').textContent;"
        said = self.hud(page, listed)
        self.assertIn("refused the token", said)
        self.assertNotIn("CORS", said)
        dead, address = fixture.serve(fixture.QuietHandler)
        stop_servers(dead)
        self.configure(address, "")
        page, _ = self.open_with_hud("/strict?dead")
        self.assertIn("did not answer", self.hud(page, listed))

    def test_frame_pick_and_unknown_network_metrics(self):
        page, _ = self.open_with_hud()
        picked = self.hud(page, "H.attachFrames(); const el = document.getElementById('frame').contentDocument.getElementById('inner');"
                                " H.pick(); el.click(); return H.lastPick && H.lastPick.selector;")
        self.assertEqual(picked, "#frame >>> #inner")
        self.assertEqual(self.hud(page, "const s = H.perfSnapshot(); return [s.fetch_count, s.xhr_count, s.ws_msg_rate, s.ws_msg_count];"), [None] * 4)

    def test_first_click_opens_options_and_options_check_the_store(self):
        self.configure("", "")
        _, tab = self.open("/strict?first")
        self.sw(f"toggle({tab})")
        options = self.browser.target("page", "options.html")
        self.addCleanup(self.browser.send, "Page.close", None, options)
        wait_for(lambda: self.browser.js(options, "document.readyState === 'complete' && !!document.getElementById('form')"))
        fill = ("(async () => {{ const said = document.getElementById('status'); store.value = {0}; token.value = {1}; said.textContent = '';"
                " document.getElementById('form').requestSubmit();"
                " while (!said.textContent || said.textContent === 'Testing...') await new Promise(r => setTimeout(r, 50));"
                " return said.textContent; }})()")
        for address, token, expected in ((self.store_url + "/api/diagnostics/observation", self.token, "The store answered."),
                                         (self.store_url, "wrong", "refused the token"), ("https://example.test", "", "must be on this machine")):
            said = self.browser.js(options, fill.format(json.dumps(address), json.dumps(token)))
            self.assertIn(expected, said)
        self.assertEqual(self.sw("FHUD.load().then(s => s.store)"), self.store_url)


class ExtensionReloadTests(fixture.ExtensionCase):
    """Its own class: reloading the extension replaces the service worker the other tests share."""

    def reload_extension(self):
        self.sw("self.beforeReload = true")
        old = next(t["targetId"] for t in self.browser.send("Target.getTargets")["targetInfos"] if t["type"] == "service_worker" and self.ext_id in t["url"])
        # Loading the same folder again is what the Reload button does; chrome.runtime.reload() leaves the worker stopped in headless mode.
        self.browser.send("Extensions.loadUnpacked", {"path": str(self.ws.parent / "ext")})
        wait_for(lambda: all(t["targetId"] != old for t in self.browser.send("Target.getTargets")["targetInfos"]))
        type(self).worker = self.browser.target("service_worker", self.ext_id)
        wait_for(lambda: self.sw("typeof toggle === 'function' && !self.beforeReload"))

    def test_extension_reload_shows_off_until_the_next_click(self):
        page, tab = self.open_with_hud()
        _, untouched = self.open("/strict?never-on")
        self.reload_extension()
        wait_for(lambda: self.badge(tab)[0] == "off")
        self.assertIn("reload this page, then click", self.badge(tab)[1])
        self.assertEqual(self.badge(untouched)[0], "", "a tab where the HUD was never on says nothing")
        self.browser.js(page, "window.beforeReload = true")
        self.browser.send("Page.reload", session=page)
        wait_for(lambda: self.browser.js(page, "!window.beforeReload && document.readyState === 'complete'"))
        wait_for(lambda: self.badge(tab)[0] == "off")
        self.assertFalse(self.browser.js(page, f"!!{HUD}"))
        self.sw(f"toggle({tab})")
        self.assertEqual(self.badge(tab)[0], "on")
        self.assertEqual(self.hud(page, "return (await H.logObservation('note', 'after the reload')).http;"), 201)
        self.sw(f"toggle({tab})")
        self.assertEqual(self.badge(tab)[0], "", "hiding it by hand is not a lost tab")

    def test_a_second_reload_keeps_the_off_badge(self):
        page, tab = self.open_with_hud()
        self.sw("chrome.storage.local.set({'tab:999999999': true})")  # a tab that closed while the extension was off
        for _ in range(2):
            self.reload_extension()
            wait_for(lambda: self.badge(tab)[0] == "off", timeout=10)
        self.browser.send("Page.reload", session=page)
        wait_for(lambda: self.browser.js(page, f"document.readyState === 'complete' && !{HUD}"))
        self.sw(f"toggle({tab})")
        self.assertEqual(self.badge(tab)[0], "on")
        kept = self.sw("chrome.storage.local.get(null).then(o => Object.keys(o).filter(k => k.startsWith('tab:')))")
        self.assertEqual(kept, [f"tab:{tab}"], "a closed tab is forgotten")

    def test_the_icon_speaks_while_a_slow_page_loads(self):
        page, tab = self.open_with_hud("/slow")
        self.addCleanup(PageHandler.gate.set)
        state = "document.readyState"
        for badge, after in (("\u2026", "on"), ("off", "off")):
            if badge == "off":
                self.reload_extension()
                wait_for(lambda: self.badge(tab)[0] == "off")
            PageHandler.gate.clear()
            self.browser.js(page, "window.beforeReload = true")
            self.browser.send("Page.reload", session=page)
            wait_for(lambda: self.browser.js(page, "!window.beforeReload && !!document.querySelector('iframe')"))
            wait_for(lambda: self.badge(tab)[0] == badge, timeout=10)
            self.assertNotEqual(self.browser.js(page, state), "complete")
            PageHandler.gate.set()
            wait_for(lambda: self.browser.js(page, state) == "complete")
            wait_for(lambda: self.badge(tab)[0] == after)

    def test_click_before_the_page_reload_says_to_reload_it(self):
        _, tab = self.open_with_hud()
        self.reload_extension()
        wait_for(lambda: self.badge(tab)[0] == "off")
        self.sw(f"toggle({tab})")
        badge, title = self.badge(tab)
        self.assertEqual(badge, "!")
        self.assertIn("reload this page and click again", title)


class ExtensionShotTests(fixture.ExtensionCase):
    """Shots on a strict page: the page's own font, previews after a reload and the viewer."""

    def test_shot_keeps_the_web_font_of_the_page(self):
        """OBS-046: the font file is the page's, not the store's, so it must not go through the relay."""
        PageHandler.font = FONT
        page, _ = self.open_with_hud("/font-page")
        shown = self.browser.js(page, "document.fonts.ready.then(() => [words.offsetHeight, [...document.fonts].filter(f => f.status === 'loaded').length])")
        self.assertEqual(shown, [120, 1], "the page itself must show one line in the web font")
        shot = self.hud(page, "return H.capture(document.getElementById('words'), {});")
        self.assertEqual((shot["tier"], shot["failures"]), (1, []))
        self.assertEqual(_lines(_rows(shot)), 1, "text wrapped: the web font was not used")

    def reload(self, page, tab):
        self.browser.js(page, "window.beforeReload = true")
        self.browser.send("Page.reload", session=page)
        wait_for(lambda: self.browser.js(page, f"!window.beforeReload && document.readyState === 'complete' && !!{HUD}"))
        wait_for(lambda: self.badge(tab)[0] == "on")

    def test_previews_come_back_after_a_reload(self):
        """OBS-037: in the drawer card and in the dialog, byte for byte, without losing what is being typed."""
        page, tab = self.open_with_hud()
        made = self.hud(page, "const r = await H.logObservation('note', 'preview me'); const it = {id: r.id};"
                              " const up = await H.captureObservation(it, true); return [r.id, up.http, H.capThumbs[r.id][1]];")
        obs_id, http, sent = made
        self.assertEqual(http, 201)
        self.reload(page, tab)
        card = f"H.drawerEl.querySelector('[data-obs-id={obs_id}]')"
        wait_thumb = ("const thumb = async root => { for (const end = Date.now() + 50000; Date.now() < end;) { const t = root().querySelectorAll('[data-da=shot-thumb]');"
                      " if (t.length && t[0].naturalWidth) return [t.length, t[0].src]; await new Promise(r => setTimeout(r, 50)); } return 'no preview'; };")
        shown = self.hud(page, f"{wait_thumb} const before = Object.keys(H.capThumbs).length; H.drawerEl.hidden = false; await H.refreshDrawer();"
                               f" {card}.querySelector('[data-da=select]').click(); const msg = {card}.querySelector('[data-da=msg]'); msg.value = 'typing';"
                               f" const got = await thumb(() => {card}); return [before, got, {card}.querySelector('[data-da=msg]') === msg && msg.value];")
        self.assertEqual(shown, [0, [1, sent], "typing"])
        stored = Path(self.ws / store.get_observation(self.ws, obs_id)["screenshots"][0]["path"]).read_bytes()
        self.assertEqual(base64.b64decode(shown[1][1].split(",", 1)[1]), stored)
        self.reload(page, tab)
        dialog = self.hud(page, f"{wait_thumb} H.openInComposer(await H.getObservation('{obs_id}'));"
                                " return thumb(() => H.panelEl.querySelector('[data-a=saved-shots]'));")
        self.assertEqual(dialog, [1, sent])

    def test_shot_viewer_works_on_a_strict_page(self):
        """OBS-049: Trusted Types and `default-src 'none'`. The clipboard is replaced, so the real one keeps its content."""
        page, _ = self.open_with_hud()
        obs_id = self.hud(page, "const r = await H.logObservation('note', 'view me'); await H.captureObservation({id: r.id}, true); return r.id;")
        seen = self.hud(page, "window.clip = []; Object.defineProperty(navigator, 'clipboard', {configurable: true, value: {writeText: async t => { clip.push(t); }}});"
                              f" H.drawerState.selectedId = '{obs_id}'; H.drawerEl.hidden = false; await H.refreshDrawer();"
                              " H.drawerEl.querySelector('[data-da=shot-open]').click(); const v = s => H.panelEl.querySelector('.fh-view [data-v=' + s + ']');"
                              " for (let i = 0; i < 100 && !(v('img').naturalWidth && !v('path').matches('[aria-disabled=true]')); i++) await new Promise(r => setTimeout(r, 50));"
                              " v('path').click(); await new Promise(r => setTimeout(r, 50)); const b = v('tab').getBoundingClientRect();"
                              " return [v('img').naturalWidth > 0, clip, b.x + b.width / 2, b.y + b.height / 2];")
        stored = (self.ws / store.get_observation(self.ws, obs_id)["screenshots"][0]["path"]).resolve()
        self.assertEqual(seen[:2], [True, [str(stored)]])
        for kind in ("mousePressed", "mouseReleased"):
            self.browser.send("Input.dispatchMouseEvent", {"type": kind, "x": seen[2], "y": seen[3], "button": "left", "clickCount": 1}, page)
        said = "return H.panelEl.querySelector('.fh-view [data-v=say]').textContent;"
        self.assertEqual(wait_for(lambda: self.hud(page, said)), "Opened in a new tab")
        tab = self.browser.target("page", "blob:" + self.site)
        self.addCleanup(self.browser.send, "Page.close", None, tab)
        self.assertTrue(wait_for(lambda: self.browser.js(tab, "document.images.length && document.images[0].naturalWidth > 0")), "the new tab shows no picture")


if __name__ == "__main__":
    unittest.main()
