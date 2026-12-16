#!/usr/bin/env python3
"""Chrome-gated repro of OBS-005: the first "Full page" capture stored a tier 5 placeholder ("tier1: Error"), the second click got tier 1.

The live failure was a non-taint tier 1 error: the foreignObject SVG image failing to decode on the first run. This test
replays it deterministically by making the first N `data:image/svg+xml` image loads fire `onerror`, then checks that the
HUD retries a picked element once (tier 1 on a transient failure), stops after two attempts on a persistent one, never
retries full page, and records a readable reason (`svg_decode_failed`, not the bare `Error`). Runs the real bundle in headless Chrome; skips without Chrome.
"""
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
from test_observation_hud_capture import _chrome_available, _serve, wait_debug_port  # noqa: E402

STUB = """(() => { const H = window.__FRONTIER_HUD__; window.__posts = []; H.baseEndpoint = '/x';
  H.rawFetch = (url, opts) => { const b = JSON.parse(opts.body); window.__posts.push(b);
    return Promise.resolve({ status: 201, json: () => Promise.resolve({ n: window.__posts.length, tier: b.tier }) }); };
  const Real = window.Image, desc = Object.getOwnPropertyDescriptor(HTMLImageElement.prototype, 'src');
  window.__svgLoads = 0;
  window.Image = function () { const img = new Real();
    Object.defineProperty(img, 'src', { get() { return desc.get.call(img); }, set(v) {
      if (String(v).startsWith('data:image/svg+xml')) { window.__svgLoads++;
        if (window.__svgFails > 0) { window.__svgFails--; setTimeout(() => img.onerror && img.onerror(new Event('error')), 0); return; } }
      desc.set.call(img, v); } });
    return img; }; })()"""


def _brief(state):
    """Assertion context without the base64 PNG bodies."""
    return {"loads": state["loads"], "posts": [{k: v for k, v in p.items() if k != "png"} for p in state["posts"]]}


@unittest.skipUnless(_chrome_available(), "Chrome/Chromium not available")
class HudCaptureRetry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.main, cls.cross = _serve(False), _serve(True)
        cls.profile = Path(tempfile.mkdtemp()).resolve()
        cls.proc = subprocess.Popen(
            [find_chrome_executable(), "--headless=new", "--remote-debugging-port=0", f"--user-data-dir={cls.profile}",
             "--no-first-run", "--hide-scrollbars", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        cls.port = wait_debug_port(cls.profile, cls.proc)

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        cls.proc.wait(timeout=15)
        cls.main.shutdown()
        cls.cross.shutdown()
        shutil.rmtree(cls.profile, ignore_errors=True)

    def _capture(self, svg_fails, selector=None):
        return asyncio.run(self._capture_async(svg_fails, selector))

    async def _capture_async(self, svg_fails, selector):
        tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{self.port}/json"))
        cdp = CDPSession(await connect_ws(next(t for t in tabs if t["type"] == "page")["webSocketDebuggerUrl"]))
        ev = lambda e: cdp.send("Runtime.evaluate", {"expression": e, "returnByValue": True, "awaitPromise": True})  # noqa: E731
        await cdp.send("Page.enable")
        await cdp.send("Page.navigate", {"url": f"http://127.0.0.1:{self.main.server_address[1]}/fixture.html?xp={self.cross.server_address[1]}&xo=/xo.png"})
        for _ in range(80):
            await asyncio.sleep(0.25)
            if (await ev("window.fixtureReady&&fixtureReady()"))["result"].get("value"):
                break
        await ev("window.__FRONTIER_DEBUG__=true;window.__FRONTIER_OBS_ENDPOINT__='/x/observation'")
        await ev(observation_assets.hud_bundle())
        await ev(STUB)
        await ev(f"window.__svgFails = {svg_fails}")
        item = json.dumps({"id": "OBS-001", "selector": selector})
        res = await ev(f"window.__FRONTIER_HUD__.captureObservation({item}, {'false' if selector else 'true'})")
        state = await ev("({posts: window.__posts, loads: window.__svgLoads})")
        return res["result"].get("value"), state["result"].get("value")

    def test_transient_first_decode_failure_is_retried_to_a_real_image(self):
        res, st = self._capture(1, "#styled")
        self.assertEqual((res["http"], res["tier"], st["loads"], len(st["posts"])), (201, 1, 2, 1), (res, _brief(st)))
        self.assertTrue(st["posts"][0].get("png"), "retry should upload a real image")
        self.assertIn("attempt1: tier1: svg_decode_failed", st["posts"][0]["failures"])

    def test_persistent_failure_stops_after_two_attempts_with_a_readable_reason(self):
        res, st = self._capture(99, "#styled")
        post = st["posts"][0]
        self.assertEqual((res["tier"], st["loads"], len(st["posts"]), "png" in post), (5, 2, 1, False), (res, _brief(st)))
        self.assertEqual(post["failures"], ["attempt1: tier1: svg_decode_failed", "tier1: svg_decode_failed"])
        self.assertEqual(post["capture_failed"], "tier1: svg_decode_failed")

    def test_full_page_failure_is_not_retried(self):
        """A second full-page pass doubles the main-thread cost and cannot fix a deterministic failure."""
        res, st = self._capture(99)
        post = st["posts"][0]
        self.assertEqual((res["tier"], st["loads"], len(st["posts"]), "png" in post), (5, 1, 1, False), (res, _brief(st)))
        self.assertEqual((post["failures"], post["capture_failed"]), (["tier1: svg_decode_failed"], "tier1: svg_decode_failed"))

    # The fixture's full page holds a CORS cross-origin image, so a clean full-page capture is tier 2 after two decodes.
    def test_clean_capture_does_not_retry(self):
        res, st = self._capture(0)
        self.assertEqual((res["tier"], st["loads"], st["posts"][0]["failures"]), (2, 2, ["tier1: tainted cross-origin media"]), (res, _brief(st)))


if __name__ == "__main__":
    unittest.main()
