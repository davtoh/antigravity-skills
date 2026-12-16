#!/usr/bin/env python3
"""Chrome-gated OBS-015 C, D, E, G: shot chips show pending, uploading and error states; a pick says what was picked and how it
relates to what is attached; the Attach menu closes; "Link" lines up with its input. Real bundle, real mouse and keyboard."""
import asyncio
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
import observation_assets  # noqa: E402
from cdp_chrome import find_chrome_executable  # noqa: E402
from cdp_transport import CDPSession, connect_ws  # noqa: E402
from test_observation_hud_capture import _chrome_available, wait_debug_port  # noqa: E402
from test_observation_hud_host_css import HOST_CSS  # noqa: E402

PAGE = f"""<!doctype html><html><head><style>{HOST_CSS}</style></head><body>
<div class="card hero" style="width:300px;padding:20px"><img class="course-banner wide" alt="" style="display:block;width:100px;height:40px"></div>
<section style="width:300px;height:60px;overflow:hidden"></section><div id="host" style="width:300px;height:40px"></div></body></html>"""
# A fake store: `gate` holds uploads until released, `fail` refuses them, `refuse` refuses PATCH.
BOOT = """(() => { const H = window.H = window.__FRONTIER_HUD__, q = s => H.panelEl.querySelector(s);
  const net = window.net = { fail: null, refuse: false, gate: null, shots: [], n: 1, patches: [] };
  const item = () => ({ id: 'OBS-001', kind: 'note', status: 'open', message: 'm', page_path: '/', related_ids: [], screenshots: net.shots, elements: window.els || [] });
  H.rawFetch = async (url, o) => { const reply = (status, body) => ({ status, json: async () => body });
    if (o.method === 'PATCH') { if (net.refuse) return reply(500, { message: 'disk full' }); window.els = JSON.parse(o.body).elements; return reply(200, item()); }
    if (/screenshot$/.test(url)) { if (net.gate) await net.gate; if (net.fail === 'network') throw new Error('offline');
      if (net.fail) return reply(413, { message: net.fail }); const s = { n: net.n++, tier: 1, path: 'p' }; net.shots = net.shots.concat(s); return reply(201, s); }
    if (o.method === 'POST') return reply(201, { id: 'OBS-001' });
    return reply(200, Object.assign(item(), { observations: [item()], count: 1 })); };
  window.shot = x => Object.assign({ png: 'data:image/png;base64,AA', tier: 1, dpr: 1, failures: [] }, x);
  window.nap = () => new Promise(r => setTimeout(r, 60));
  window.chips = sel => [...H.panelEl.querySelectorAll(sel)].map(c => c.querySelector('.fh-chip-label').textContent);
  window.q = q; document.querySelector('#host').attachShadow({ mode: 'open' }).innerHTML = '<b class="deep" style="display:block;height:30px">deep</b>';
  document.querySelector('section').innerHTML = '<i></i>'.repeat(1000);
  return true; })()"""
STATES = """(async () => { const out = {}, D = '[data-a=pending-shots] > .fh-chip', C = '[data-obs-id] [data-da=up-shot]'; let open;
  H.pendingShots = [shot(), shot({ png: null, tier: 5, capture_failed: 'svg_decode_failed', failures: ['tier1: svg_decode_failed'] }), shot({ png: null, tier: 5, fetch_url: 'https://x.test/a.png', capture_failed: 'cors' })];
  H.renderPendingShots(); out.pending = chips(D); out.errChips = H.panelEl.querySelectorAll('[data-a=pending-shots] .fh-chip-err').length;
  H.pendingShots = [shot(), shot()]; net.gate = new Promise(r => { open = r; });
  H.toggleDrawer(true); await nap(); const done = H.logObservation('note', 'x'); await nap();
  out.uploading = [chips(D), chips(C)]; open(); await done; await nap();
  out.done = [chips(D), chips(C), H.panelEl.querySelectorAll('[data-da=shot-chip]').length];
  net.gate = null; net.fail = 'too large'; H.pendingShots = [shot()]; await H.logObservation('note', 'y'); await nap();
  out.error = [chips(D), chips(C)]; q('[data-obs-id] [data-da=up-drop]').click(); out.dropped = [chips(D), chips(C)];
  net.fail = 'network'; H.pendingShots = [shot(), shot()]; await H.logObservation('note', 'z'); out.offline = chips(D); out.offlineSays = q('[data-a=status]').textContent;
  H.openInComposer({ id: 'OBS-002', message: 'other' }); out.otherCard = chips(D); H.cancelEdit();
  H.upShots = {}; net.fail = null; H.toggleDrawer(false); H.renderPendingShots(); return out; })()"""
OPEN_CARD = "(async () => { H.toggleDrawer(true); await nap(); if (!q('[data-da=rel-input]')) q('.fh-item-head').click(); await nap(); return true; })()"
SAYS = "[q('[data-a=status]').textContent, q('[data-a=dstatus]').textContent]"


class FeedbackProbe:
    """Runs the page once in Chrome and leaves what it saw in `cls.out`."""

    @classmethod
    def setUpClass(cls):
        cls.profile = Path(tempfile.mkdtemp()).resolve()
        cls.proc = subprocess.Popen(
            [find_chrome_executable(), "--headless=new", "--remote-debugging-port=0", f"--user-data-dir={cls.profile}",
             "--no-first-run", "--window-size=1200,900", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        cls.port = wait_debug_port(cls.profile, cls.proc)
        cls.out = asyncio.run(cls._probe())

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        cls.proc.wait(timeout=15)
        shutil.rmtree(cls.profile, ignore_errors=True)

    @classmethod
    async def _ev(cls, expr):
        res = await cls.cdp.send("Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": True})
        if "exceptionDetails" in res:
            raise AssertionError(res["exceptionDetails"])
        return res["result"].get("value")

    @classmethod
    async def _click(cls, expr, dx=0.5):
        """Real mouse click on the element `expr` evaluates to."""
        x, y = await cls._ev(f"(() => {{ const e = {expr}; e.scrollIntoView({{ block: 'nearest' }}); const r = e.getBoundingClientRect();"
                             f" return [r.left + r.width * {dx}, r.top + r.height / 2]; }})()")
        for kind in ("mousePressed", "mouseReleased"):
            await cls.cdp.send("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left", "clickCount": 1})

    @classmethod
    async def _probe(cls):
        tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{cls.port}/json"))
        cls.cdp = CDPSession(await connect_ws(next(t for t in tabs if t["type"] == "page")["webSocketDebuggerUrl"]))
        await cls._ev(f"document.open();document.write({json.dumps(PAGE)});document.close();"
                      "window.__FRONTIER_DEBUG__=true;window.__FRONTIER_OBS_ENDPOINT__='/x/observation'")
        await cls._ev(observation_assets.hud_bundle())
        await cls._ev(BOOT)
        return {"states": await cls._ev(STATES), "picks": await cls._picks(), "drawer": await cls._drawer_picks(), "menu": await cls._menu(),
                "link": await cls._ev("['rel-input', 'link-rel'].map(a => { const r = q(`[data-da=${a}]`).getBoundingClientRect(); return [r.top, r.bottom]; })")}

    @classmethod
    async def _picks(cls):
        said = []
        banner, card = "document.querySelector('img')", "document.querySelector('.card')"
        for target, dx in ((banner, .5), (banner, .5), (card, .9), ("document.querySelector('section')", .5),
                           ("document.querySelector('#host').shadowRoot.querySelector('b')", .5)):
            await cls._ev("H.pick()")
            await cls._click(target, dx)
            said.append((await cls._ev(SAYS))[0])
        await cls._ev("H.clearPicks(); H.addPick({ selector: '#host', attrs: { tag: 'div', id: 'host' } }); H.pick()")
        await cls._click("document.querySelector('#host').shadowRoot.querySelector('b')")
        said.append((await cls._ev(SAYS))[0])
        await cls._ev("H.clearPicks()")
        return said

    @classmethod
    async def _drawer_picks(cls):
        """Attach > Pick element from a card: inside an attached element, then refused by the store."""
        said = []
        await cls._ev("window.els = [{ selector: 'div.card', attrs: { tag: 'div', class: 'card hero' } }]")
        for refuse in ("false", "true"):
            await cls._ev(f"net.refuse = {refuse}")
            await cls._ev(OPEN_CARD)
            await cls._click("q('.fh-item details summary')")
            await cls._click("q('.fh-item [data-da=attach-pick]')")
            await cls._click("document.querySelector('img')")
            await cls._ev("nap()")
            said.append((await cls._ev(SAYS))[1])
        return said + [await cls._ev("H.drawerEl.hidden"), await cls._ev("net.refuse = false, window.els.length")]

    @classmethod
    async def _menu(cls):
        out, is_open = {}, "q('.fh-item details.fh-menu').open"
        await cls._ev(OPEN_CARD)
        for name, target in (("item", "q('.fh-item [data-da=capture]')"), ("drawer", "q('.fh-item textarea')"), ("page", "document.querySelector('.card')")):
            await cls._click("q('.fh-item details summary')")
            opened = await cls._ev(is_open)
            await cls._click(target)
            out[name] = [opened, await cls._ev(is_open)]
            await cls._ev("new Promise(r => setTimeout(r, 400))")
        await cls._click("q('.fh-item details summary')")
        opened = await cls._ev(is_open)
        await cls.cdp.send("Input.dispatchKeyEvent", {"type": "keyDown", "key": "Escape", "code": "Escape", "windowsVirtualKeyCode": 27})
        out["esc"] = [opened, await cls._ev(is_open)]
        return out


@unittest.skipUnless(_chrome_available(), "Chrome/Chromium not available")
class HudFeedbackDom(FeedbackProbe, unittest.TestCase):
    def test_a_pending_shot_without_an_image_says_why(self):
        out = self.out["states"]
        self.assertEqual(out["pending"], ["Shot (pending)", "No image: svg_decode_failed", "Shot (pending)"])
        self.assertEqual(out["errChips"], 1)

    def test_uploading_chips_show_in_the_dialog_and_the_open_drawer_until_stored(self):
        out, up = self.out["states"], ["Uploading to OBS-001..."] * 2
        self.assertEqual(out["uploading"], [up, up])
        self.assertEqual(out["done"], [[], [], 2])

    def test_a_refused_upload_leaves_an_error_chip_with_the_reason_until_dismissed(self):
        out, err = self.out["states"], ["Upload to OBS-001 failed (413): too large"]
        self.assertEqual(out["error"], [err, err])
        self.assertEqual(out["dropped"], [[], []])

    def test_a_dead_network_marks_every_shot_and_stays_off_other_cards(self):
        out = self.out["states"]
        self.assertEqual(out["offline"], ["Upload to OBS-001 failed (?): Upload failed: offline"] * 2)
        self.assertIn("shot upload failed", out["offlineSays"])
        self.assertEqual(out["otherCard"], [])

    def test_a_pick_is_named_and_related_to_what_is_attached(self):
        self.assertEqual(self.out["picks"], [
            "Picked: img.course-banner", "Picked: img.course-banner (already attached)",
            "Picked: div.card (contains img.course-banner, already attached)",
            "Picked: section (large: 1000 nodes, capture may be slow)", "Picked: b.deep",
            "Picked: b.deep (inside div#host, already attached)"])

    def test_a_drawer_pick_reports_in_the_drawer_and_says_when_the_store_refuses(self):
        self.assertEqual(self.out["drawer"], ["Updated OBS-001. Picked: img.course-banner (inside div.card, already attached)",
                                              "Attach to OBS-001 failed (500): disk full", False, 2])

    def test_the_attach_menu_closes_on_a_choice_a_click_elsewhere_and_escape(self):
        self.assertEqual(self.out["menu"], {k: [True, False] for k in ("item", "drawer", "page", "esc")})

    def test_link_button_lines_up_with_its_input(self):
        self.assertEqual(*self.out["link"])


if __name__ == "__main__":
    unittest.main()
