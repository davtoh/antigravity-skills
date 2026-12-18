#!/usr/bin/env python3
"""Chrome-gated tests for OBS-005: full page captures on the first try when the page holds markup that is not valid XML,
or is so tall that the canvas would pass Chrome's 65535 px side limit. Runs the real bundle; skips without Chrome."""
import asyncio
import base64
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
from test_observation_hud_capture import _chrome_available, _serve, decode_gray, wait_debug_port  # noqa: E402

BLOCK = '<div id="block" style="width:200px;height:100px;background:#000"></div>'
# name -> script that adds the bad node to #bad. Backslashes are for JavaScript, hence raw strings.
BAD_MARKUP = {
    "framework attributes": r"""bad.innerHTML = '<a @click="go()" :class="x">vue</a>'""",
    "unbound attribute prefix": r"""bad.innerHTML = '<a foo:bar="1">ns</a>'""",
    "quote in attribute name": r"""bad.innerHTML = '<a foo"="1">q</a>'""",
    "unbound tag prefix": r"""bad.innerHTML = '<o:p>word</o:p>'""",
    "explicit xmlns attribute": r"""bad.innerHTML = '<p xmlns="http://www.w3.org/1999/xhtml" xmlns:v="">x</p>'""",
    "template content": r"""bad.innerHTML = '<template><a @click="go()">t</a></template>'""",
    "control character in text": r"""bad.textContent = 'bad\u000bchar\u0001'""",
    "control character in attribute": r"""bad.title = 'bad\u000bchar'""",
    "double hyphen comment": r"""bad.appendChild(document.createComment(' a -- b '))""",
    "lone surrogate in text": r"""bad.textContent = 'cut \ud83d emoji'""",
    "lone surrogate in attribute": r"""bad.title = 'cut \ude00 emoji'""",
}


class HudPageMixin:
    """Headless Chrome with the real bundle on a plain page; also used by the _steps and _forms tests.
    No --hide-scrollbars: it hides them in the page but not in the captured SVG image, so the two would differ."""

    @classmethod
    def setUpClass(cls):
        cls.main = _serve(False)
        cls.profile = Path(tempfile.mkdtemp()).resolve()
        cls.proc = subprocess.Popen(
            [find_chrome_executable(), "--headless=new", "--remote-debugging-port=0", f"--user-data-dir={cls.profile}",
             "--no-first-run", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        cls.port = wait_debug_port(cls.profile, cls.proc)

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        cls.proc.wait(timeout=15)
        cls.main.shutdown()
        cls.main.server_close()
        shutil.rmtree(cls.profile, ignore_errors=True)

    def _run(self, *scripts):
        return asyncio.run(self._run_async(scripts))

    async def _run_async(self, scripts):
        """Load the HUD on a plain page, run each script in order and return their values."""
        tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{self.port}/json"))
        async with await connect_ws(next(t for t in tabs if t["type"] == "page")["webSocketDebuggerUrl"]) as ws:
            cdp = CDPSession(ws)

            async def ev(expression):
                res = await cdp.send("Runtime.evaluate", {"expression": expression, "returnByValue": True, "awaitPromise": True})
                self.assertNotIn("exceptionDetails", res, expression[:200])
                return res["result"].get("value")

            await cdp.send("Page.enable")
            await cdp.send("Emulation.setDeviceMetricsOverride", {"width": 400, "height": 300, "deviceScaleFactor": 1, "mobile": False})
            await cdp.send("Page.navigate", {"url": f"http://127.0.0.1:{self.main.server_address[1]}/fixture.html"})
            for _ in range(80):
                await asyncio.sleep(0.1)
                if await ev("location.pathname === '/fixture.html' && document.readyState === 'complete'"):
                    break
            await ev(f"document.body.style.margin = '0'; document.body.innerHTML = {json.dumps(BLOCK + '<div id=bad></div>')};"
                     "window.bad = document.getElementById('bad'); window.__FRONTIER_DEBUG__ = true; window.__FRONTIER_OBS_ENDPOINT__ = '/x/observation'; 0")
            await ev(observation_assets.hud_bundle())
            return [await ev(s) for s in scripts]


@unittest.skipUnless(_chrome_available(), "Chrome/Chromium not available")
class HudCaptureXml(HudPageMixin, unittest.TestCase):
    def _assert_painted(self, shot):
        """Tier 1 on the first attempt, with the black block really painted (not an empty or blank image)."""
        self.assertEqual((shot["tier"], shot["failures"]), (1, []))
        self.assertTrue(shot["png"].startswith("data:image/png;base64,"), shot["png"][:40])
        _, _, rows = decode_gray(base64.b64decode(shot["png"].split(",", 1)[1]))
        self.assertLess(rows[50][50], 20, "block not painted")

    def test_invalid_xml_markup_is_captured_on_the_first_try(self):
        for name, script in BAD_MARKUP.items():
            with self.subTest(name):
                _, before, shot, after = self._run(
                    f"{script}; 0", "bad.outerHTML", "window.__FRONTIER_HUD__.capture(null, {full: true})", "bad.outerHTML")
                self._assert_painted(shot)
                self.assertEqual(before, after, "the live page must not change")

    def test_text_cleaning_keeps_emoji_and_whitespace(self):
        svg = self._run(
            r"bad.textContent = 'ok \ud83d\ude00\tend\ud83d'; bad.title = '\ud83d\ude00'; 0",
            "(() => { const R = window.XMLSerializer; window.XMLSerializer = function () { return { serializeToString(n) {"
            " return window.__xml = new R().serializeToString(n); } }; }; })(); 0",
            "window.__FRONTIER_HUD__.capture(bad, {}).then(() => window.__xml)")[2]
        self.assertIn("ok \U0001F600\tend<", svg)
        self.assertIn('title="\U0001F600"', svg)

    def test_page_past_the_canvas_side_limit_is_scaled_down(self):
        # maxPixels is raised so only the side cap can keep the 70000 px page encodable.
        shot = self._run("bad.style.height = '69900px'; 0",
                         "window.__FRONTIER_HUD__.capture(null, {full: true, maxPixels: 1e9}).then(r => ({tier: r.tier, size: r.size,"
                         " failures: r.failures, head: String(r.png).slice(0, 22), length: String(r.png).length}))")[1]
        self.assertEqual((shot["tier"], shot["failures"], shot["head"]), (1, [], "data:image/png;base64,"))
        self.assertLessEqual(shot["size"]["h"], 65535)
        self.assertGreater(shot["size"]["h"], 65000)
        self.assertGreater(shot["length"], 1000)

    def test_empty_png_is_a_failure_not_tier_1(self):
        shot = self._run("HTMLCanvasElement.prototype.toDataURL = () => 'data:,'; 0",
                         "window.__FRONTIER_HUD__.capture(null, {full: true})")[1]
        self.assertEqual((shot["tier"], shot["png"], shot["failures"]), (5, None, ["tier1: empty_png"]))


if __name__ == "__main__":
    unittest.main()
