#!/usr/bin/env python3
"""Chrome-gated: the HUD answers agent capture requests (OBS-017, D2/D3/D4).

Runs the real bundle in headless Chrome; `window.fetch` is replaced by an in-page fake of the `/capture-requests`,
observation and screenshot routes before the bundle loads, so H.req and the recorder both go through it. Skips without Chrome.
"""
import asyncio
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
import observation_assets  # noqa: E402
from _cdp_page import run_on_page, stop_servers  # noqa: E402
from cdp_chrome import find_chrome_executable  # noqa: E402
from test_observation_hud_capture import _chrome_available, _serve, wait_debug_port  # noqa: E402

FAKE = r"""(() => {
  const S = window.__srv = { calls: [], reqs: [], shots: 0, uploads: [], noEvict: [], afterClaim: null, afterUpload: null, claimTaken: false }, real = window.fetch;
  const reply = (status, body) => Promise.resolve({ status, json: () => Promise.resolve(JSON.parse(JSON.stringify(body))) });
  const closed = r => reply(409, { error: 'request_closed', message: r.request_id + ' is ' + r.status, request: r });
  window.fetch = function (url, opts) {
    url = String(url); opts = opts || {};
    if (url.indexOf('/x/') !== 0) return real.apply(window, arguments);
    const m = opts.method || 'GET', body = opts.body ? JSON.parse(opts.body) : {};
    S.calls.push(m + ' ' + url);
    if (url === '/x/capture-requests/next') return reply(200, { request: S.reqs.find(r => r.status === 'pending') || null });
    const rq = url.match(/^\/x\/capture-requests\/(REQ-\w+)(?:\/(claim|complete))?$/);
    if (rq) {
      const r = S.reqs.find(x => x.request_id === rq[1]);
      if (!r) return reply(404, { error: 'not_found' });
      if (!rq[2]) return reply(200, r);
      if (rq[2] === 'claim') {
        if (r.status !== 'pending') return closed(r);
        if (S.claimTaken) { r.status = 'claimed'; return closed(r); }
        r.status = 'claimed'; if (S.afterClaim) S.afterClaim(); return reply(200, r);
      }
      if (!['pending', 'claimed'].includes(r.status) || (body.outcome === 'captured' && r.status !== 'claimed')) return closed(r);
      r.status = body.outcome; r.result = body.shot ? { n: body.shot.n, tier: body.shot.tier, message: body.message } : { message: body.message || '' };
      return reply(200, r);
    }
    if (url === '/x/observations/OBS-001') return reply(200, { id: 'OBS-001', screenshots: new Array(S.shots).fill({}) });
    if (url === '/x/observations/OBS-001/screenshot' && m === 'POST') {
      S.noEvict.push(body.no_evict === true);
      if (body.no_evict && S.shots >= 5) return reply(409, { error: 'shot_cap', message: 'OBS-001 already has 5 shots' });
      const n = ++S.shots; S.uploads.push(body.tier); if (S.afterUpload) S.afterUpload();
      return reply(201, { n, tier: body.tier });
    }
    return reply(200, { observations: [], count: 0 });
  };
  window.__addReq = extra => {
    const r = Object.assign({ request_id: 'REQ-' + String(S.reqs.length + 1).padStart(8, '0'), obs_id: 'OBS-001', page_path: location.pathname,
      full: false, targets: ['#styled'], note: 'show the card', status: 'pending', result: null }, extra || {});
    S.reqs.push(r); return r.request_id;
  };
})()"""
STATE = "({calls: __srv.calls, reqs: __srv.reqs, shots: __srv.shots, uploads: __srv.uploads, noEvict: __srv.noEvict})"
BANNER = """(() => { const b = document.querySelector('#__frontier_hud__ [data-a=req-banner]');
  return {hidden: b.hidden, text: b.textContent, once: !!b.querySelector('[data-a=req-once]'), session: !!b.querySelector('[data-a=req-session]'),
          deny: !!b.querySelector('[data-a=req-deny]'), injected: !!b.querySelector('img,script')}; })()"""


def click(action):
    return f"document.querySelector('#__frontier_hud__ [data-a={action}]').click()"


class _HudPage(unittest.TestCase):
    """One headless Chrome per test class; each test loads the fixture page, the fake store and the bundle."""
    @classmethod
    def setUpClass(cls):
        cls.main = _serve(False)
        cls.profile = Path(tempfile.mkdtemp()).resolve()
        cls.proc = subprocess.Popen(
            [find_chrome_executable(), "--headless=new", "--remote-debugging-port=0", f"--user-data-dir={cls.profile}",
             "--no-first-run", "--hide-scrollbars", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        cls.port = wait_debug_port(cls.profile, cls.proc)

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        cls.proc.wait(timeout=15)
        stop_servers(cls.main)
        shutil.rmtree(cls.profile, ignore_errors=True)

    def run_page(self, steps):
        return run_on_page(self.port, self._run, steps)

    async def _run(self, cdp, steps):
        self.cdp = cdp
        await cdp.send("Page.enable")
        await self.load()
        return await steps(self)

    async def ev(self, expr):
        res = await self.cdp.send("Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": True})
        return res["result"].get("value")

    async def load(self):
        port = self.main.server_address[1]
        await self.cdp.send("Page.navigate", {"url": f"http://127.0.0.1:{port}/fixture.html?xp={port}&xo=/xo.png"})
        for _ in range(80):
            await asyncio.sleep(0.1)
            if await self.ev("window.fixtureReady&&fixtureReady()"):
                break
        await self.ev("window.__FRONTIER_DEBUG__=true;window.__FRONTIER_OBS_ENDPOINT__='/x/observation'")
        await self.ev(FAKE)
        await self.ev(observation_assets.hud_bundle())
        await self.ev("window.__FRONTIER_HUD__.stopRequestPolling()")  # the tests drive each poll themselves

    async def poll(self):
        return await self.ev("window.__FRONTIER_HUD__.pollRequests()")

    async def settle(self, idx):
        for _ in range(150):
            if (await self.ev(f"__srv.reqs[{idx}].status")) not in ("pending", "claimed"):
                break
            await asyncio.sleep(0.1)
        return await self.ev(STATE)


@unittest.skipUnless(_chrome_available(), "Chrome/Chromium not available")
class HudRequestPrompt(_HudPage):
    """D2 and D3: the banner, its choices, and when it asks."""

    def test_wrong_page_names_the_page_and_never_claims(self):
        async def steps(t):
            await t.ev("__addReq({page_path: '/other.html', note: '<img src=x onerror=alert(1)>'})")
            return await t.poll(), await t.ev(BANNER), await t.ev(STATE)
        res, banner, state = self.run_page(steps)
        self.assertEqual(res, "waiting")
        self.assertIn("Open /other.html", banner["text"])
        self.assertIn("<img src=x", banner["text"])  # the agent's note is shown as text, never as markup
        self.assertFalse(banner["injected"])
        self.assertEqual((banner["hidden"], banner["once"], banner["session"], banner["deny"]), (False, False, False, True))
        self.assertFalse([c for c in state["calls"] if "/claim" in c], state["calls"])
        self.assertEqual(state["reqs"][0]["status"], "pending")

    def test_same_path_on_another_site_is_not_offered_and_names_that_site(self):
        async def steps(t):
            await t.ev("__addReq({site: 'https://a.example.test'}); window.__FRONTIER_HUD__.reqState.session = true")
            other = await t.poll(), await t.ev(BANNER), await t.ev(STATE)
            await t.ev("__srv.reqs[0].status = 'denied'; __addReq({site: location.origin}); window.__FRONTIER_HUD__.reqState.session = false")
            return other, await t.poll(), await t.ev(BANNER)
        (res, banner, state), _, here = self.run_page(steps)
        self.assertEqual((res, banner["once"], banner["deny"]), ("waiting", False, True))  # not even with the session approval
        self.assertIn("Open https://a.example.test/fixture.html", banner["text"])
        self.assertFalse([c for c in state["calls"] if "/claim" in c], state["calls"])
        self.assertTrue(here["once"])

    def test_missing_selector_names_it_and_never_claims(self):
        async def steps(t):
            await t.ev("__addReq({targets: ['#nope']})")
            return await t.poll(), await t.ev(BANNER), await t.ev(STATE)
        res, banner, state = self.run_page(steps)
        self.assertEqual(res, "waiting")
        self.assertIn("#nope", banner["text"])
        self.assertFalse(banner["once"])
        self.assertEqual(state["reqs"][0]["status"], "pending")

    def test_allow_once_captures_then_the_next_request_asks_again(self):
        async def steps(t):
            await t.ev("__addReq()")
            first = (await t.poll(), await t.ev(BANNER))
            await t.ev(click("req-once"))
            state = await t.settle(0)
            await t.ev("__addReq()")
            return first, state, await t.poll(), await t.ev(BANNER)
        (res1, banner1), state, res2, banner2 = self.run_page(steps)
        self.assertEqual(res1, "waiting")
        self.assertIn("#styled", banner1["text"])
        self.assertIn("show the card", banner1["text"])
        self.assertTrue(banner1["once"] and banner1["session"] and banner1["deny"])
        self.assertEqual(state["reqs"][0]["status"], "captured", state)
        self.assertEqual(state["reqs"][0]["result"]["n"], 1)
        self.assertEqual((state["shots"], state["noEvict"]), (1, [True]))
        self.assertEqual((res2, banner2["hidden"], banner2["once"]), ("waiting", False, True))

    def test_allow_for_session_skips_the_prompt_until_reload(self):
        async def steps(t):
            await t.ev("__addReq()")
            await t.poll()
            await t.ev(click("req-session"))
            first = await t.settle(0)
            await t.ev("__addReq()")
            auto = await t.poll()
            second = await t.settle(1)
            await t.load()
            await t.ev("__addReq()")
            return first, auto, second, await t.poll(), await t.ev(BANNER)
        first, auto, second, after_reload, banner = self.run_page(steps)
        self.assertEqual(first["reqs"][0]["status"], "captured")
        self.assertEqual(auto, "auto")
        self.assertEqual(second["reqs"][1]["status"], "captured")
        self.assertEqual((after_reload, banner["once"]), ("waiting", True))

    def test_deny_completes_denied_and_captures_nothing(self):
        async def steps(t):
            await t.ev("__addReq()")
            await t.poll()
            await t.ev(click("req-deny"))
            return await t.settle(0), await t.ev(BANNER)
        state, banner = self.run_page(steps)
        self.assertEqual(state["reqs"][0]["status"], "denied")
        self.assertEqual((state["shots"], banner["hidden"]), (0, True))
        self.assertFalse([c for c in state["calls"] if "/claim" in c or "/screenshot" in c], state["calls"])


@unittest.skipUnless(_chrome_available(), "Chrome/Chromium not available")
class HudRequestGuards(_HudPage):
    """No polling when hidden or in traces, the shot cap after claim, and a request another tab took."""

    def test_hidden_tab_does_not_poll(self):
        async def steps(t):
            await t.ev("__addReq(); Object.defineProperty(document, 'visibilityState', {get: () => 'hidden', configurable: true})")
            return await t.poll(), await t.ev(STATE)
        res, state = self.run_page(steps)
        self.assertEqual((res, [c for c in state["calls"] if "capture-requests" in c]), ("hidden", []))

    def test_polls_stay_out_of_a_running_recording(self):
        async def steps(t):
            await t.ev("window.__FRONTIER_HUD__.record()")
            await t.poll()
            await t.ev("fetch('/x/page-data').then(r => r.json())")
            await t.poll()
            return await t.ev("window.__FRONTIER_HUD__.timeline.map(e => e.type + ' ' + e.target)")
        timeline = self.run_page(steps)
        self.assertIn("fetch /x/page-data", timeline)
        self.assertFalse([e for e in timeline if "capture-requests" in e], timeline)

    def test_manual_shot_reaching_the_cap_after_claim_fails_without_uploading(self):
        async def steps(t):
            await t.ev("__srv.afterClaim = () => { __srv.shots = 5; }; __addReq()")
            await t.poll()
            await t.ev(click("req-once"))
            return await t.settle(0)
        state = self.run_page(steps)
        self.assertEqual(state["reqs"][0]["status"], "failed")
        self.assertIn("reached 5 shots", state["reqs"][0]["result"]["message"])
        self.assertEqual((state["shots"], state["uploads"]), (5, []))

    def test_only_the_room_left_under_the_cap_is_uploaded(self):
        async def steps(t):
            await t.ev("__srv.shots = 4; __addReq({targets: ['#styled', '#cv']})")
            await t.poll()
            await t.ev(click("req-once"))
            return await t.settle(0)
        state = self.run_page(steps)
        self.assertEqual((state["reqs"][0]["status"], state["shots"], len(state["uploads"])), ("captured", 5, 1), state)
        self.assertIn("1 skipped", state["reqs"][0]["result"]["message"])

    def test_request_taken_by_another_tab_drops_the_prompt(self):
        async def steps(t):
            await t.ev("__addReq()")
            await t.poll()
            await t.ev("__srv.reqs[0].status = 'claimed'")
            await t.ev(click("req-once"))
            await asyncio.sleep(0.3)
            return await t.ev(STATE), await t.ev(BANNER)
        state, banner = self.run_page(steps)
        self.assertTrue(banner["hidden"])
        self.assertEqual(state["shots"], 0)
        self.assertFalse([c for c in state["calls"] if "/claim" in c], state["calls"])

    def test_claim_lost_to_another_tab_captures_nothing_and_frees_the_tab(self):
        async def steps(t):
            await t.ev("__srv.claimTaken = true; __addReq()")
            done = await t.ev("window.__FRONTIER_HUD__.runRequest(__srv.reqs[0])")
            return done, await t.ev(STATE), await t.poll()
        done, state, after = self.run_page(steps)
        self.assertEqual(done["error"], "request_closed")
        self.assertEqual((state["shots"], state["uploads"]), (0, []))
        self.assertEqual(after, "idle")  # not 'busy': the next request can still be answered

    def test_shot_added_elsewhere_mid_upload_is_refused_not_evicted(self):
        async def steps(t):
            await t.ev("__srv.shots = 3; __srv.afterUpload = () => { __srv.afterUpload = null; __srv.shots++; }; __addReq({targets: ['#styled', '#cv']})")
            await t.poll()
            await t.ev(click("req-once"))
            return await t.settle(0)
        state = self.run_page(steps)
        req = state["reqs"][0]
        self.assertEqual((req["status"], req["result"]["n"], state["shots"], state["noEvict"]), ("captured", 4, 5, [True, True]), state)
        self.assertIn("then OBS-001 reached 5 shots", req["result"]["message"])


if __name__ == "__main__":
    unittest.main()
