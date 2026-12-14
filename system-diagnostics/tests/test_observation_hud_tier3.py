#!/usr/bin/env python3
"""Chrome-gated: the HUD falls back to tier 3 (`fetch_url`) for a cross-origin image it cannot read, then to tier 5 if refused.

Runs the real bundle in headless Chrome and stubs only the network layer to record what the HUD posts. Skips without Chrome.
"""
import asyncio
import json
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
import observation_assets  # noqa: E402
from cdp_chrome import find_chrome_executable  # noqa: E402
from cdp_transport import CDPSession, connect_ws  # noqa: E402
from test_observation_hud_capture import _chrome_available, _serve  # noqa: E402

STUB = """(() => { const H = window.__FRONTIER_HUD__; window.__posts = []; H.baseEndpoint = '/x';
  H.rawFetch = (url, opts) => { const b = JSON.parse(opts.body); window.__posts.push(b);
    const ok = b.fetch_url ? window.__tier3ok : true;
    return Promise.resolve({ status: ok ? 201 : 403, json: () => Promise.resolve(ok ? { n: 1, tier: b.fetch_url ? 3 : b.tier } : { error: 'forbidden_target', message: 'refused' }) }); }; })()"""


@unittest.skipUnless(_chrome_available(), "Chrome/Chromium not available")
class HudTier3Fallback(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.main, cls.cross = _serve(False), _serve(True)
        cls.profile = Path(tempfile.mkdtemp()).resolve()
        cls.proc = subprocess.Popen(
            [find_chrome_executable(), "--headless=new", "--remote-debugging-port=0", f"--user-data-dir={cls.profile}",
             "--no-first-run", "--hide-scrollbars", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        marker = cls.profile / "DevToolsActivePort"
        for _ in range(100):
            if marker.exists() and marker.read_text().strip():
                cls.port = int(marker.read_text().split()[0])
                return
            time.sleep(0.1)
        raise unittest.SkipTest("Chrome did not expose a debug port")

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        cls.proc.wait(timeout=15)
        cls.main.shutdown()
        cls.cross.shutdown()
        shutil.rmtree(cls.profile, ignore_errors=True)

    def _capture(self, selector, xo, tier3_ok):
        return asyncio.run(self._capture_async(selector, xo, tier3_ok))

    async def _capture_async(self, selector, xo, tier3_ok):
        tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{self.port}/json"))
        cdp = CDPSession(await connect_ws(next(t for t in tabs if t["type"] == "page")["webSocketDebuggerUrl"]))
        ev = lambda e: cdp.send("Runtime.evaluate", {"expression": e, "returnByValue": True, "awaitPromise": True})  # noqa: E731
        await cdp.send("Page.enable")
        await cdp.send("Page.navigate", {"url": f"http://127.0.0.1:{self.main.server_address[1]}/fixture.html?xp={self.cross.server_address[1]}&xo={xo}"})
        for _ in range(80):
            await asyncio.sleep(0.25)
            if (await ev("window.fixtureReady&&fixtureReady()"))["result"].get("value"):
                break
        await ev("window.__FRONTIER_DEBUG__=true;window.__FRONTIER_OBS_ENDPOINT__='/x/observation'")
        await ev(observation_assets.hud_bundle())
        await ev(STUB)
        await ev(f"window.__tier3ok = {'true' if tier3_ok else 'false'}")
        res = await ev(f"window.__FRONTIER_HUD__.captureObservation({{id: 'OBS-001', selector: '{selector}'}}, false)")
        posts = await ev("window.__posts")
        return res["result"].get("value"), posts["result"].get("value")

    def test_unreadable_cross_origin_image_goes_to_tier3_without_a_placeholder(self):
        res, posts = self._capture("#xo", "/nocors.png", True)
        self.assertEqual((res["http"], res["tier"], len(posts)), (201, 3, 1), (res, posts))
        self.assertTrue(posts[0]["fetch_url"].endswith("/nocors.png"))
        self.assertNotIn("png", posts[0])

    def test_refused_tier3_falls_back_to_a_tier5_placeholder_that_says_why(self):
        res, posts = self._capture("#xo", "/nocors.png", False)
        self.assertEqual(len(posts), 2, posts)
        self.assertEqual((posts[1]["tier"], "png" in posts[1]), (5, False))
        self.assertTrue(any(f.startswith("tier3: forbidden_target") for f in posts[1]["failures"]), posts[1]["failures"])
        self.assertEqual(res["tier"], 5)

    def test_cors_image_and_plain_elements_never_use_tier3(self):
        for selector, xo, tier in (("#xo", "/xo.png", 2), ("#styled", "/xo.png", 1)):
            res, posts = self._capture(selector, xo, True)
            self.assertEqual((res["tier"], len(posts), "fetch_url" in posts[0], bool(posts[0].get("png"))), (tier, 1, False, True), (selector, posts))


if __name__ == "__main__":
    unittest.main()
