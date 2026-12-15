#!/usr/bin/env python3
"""Chrome-gated OBS-008 check in a real DOM: the dialog's Attach menu sits after Pick, a menu click closes it, and a
Full page capture in a new observation shows a pending chip without posting. Runs the real bundle; skips without Chrome."""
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

PROBE = """(async () => { const H = window.__FRONTIER_HUD__, p = H.panelEl, posts = [];
  H.rawFetch = (url, opts) => { posts.push((opts.method || 'GET') + ' ' + url); return Promise.resolve({ status: 200, json: () => Promise.resolve({ observations: [] }) }); };
  const menu = p.querySelector('details[data-attach-menu="a"]'), prev = menu && menu.previousElementSibling;
  menu.open = true; const list = menu.querySelector('.fh-menu-list'), card = p.querySelector('[data-a=card]'); card.hidden = false;
  const up = list.getBoundingClientRect().bottom <= menu.querySelector('summary').getBoundingClientRect().top + 1;
  menu.querySelector('[data-a=att-full]').click();
  for (let i = 0; i < 100 && !H.pendingShots.length; i++) await new Promise(r => setTimeout(r, 50));
  return { menus: p.querySelectorAll('details.fh-menu').length, afterPick: prev && prev.getAttribute('data-a'), openUp: up,
    closedAfterClick: !menu.open, pending: H.pendingShots.length, chips: p.querySelectorAll('[data-a=pending-shots] [data-a=pending-shot]').length,
    screenshotPosts: posts.filter(s => /screenshot/.test(s)).length, status: p.querySelector('[data-a=status]').textContent }; })()"""


@unittest.skipUnless(_chrome_available(), "Chrome/Chromium not available")
class HudAttachDom(unittest.TestCase):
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
                break
            time.sleep(0.1)
        else:
            raise unittest.SkipTest("Chrome did not expose a debug port")
        cls.out = asyncio.run(cls._probe())

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        cls.proc.wait(timeout=15)
        cls.main.shutdown()
        cls.cross.shutdown()
        shutil.rmtree(cls.profile, ignore_errors=True)

    @classmethod
    async def _probe(cls):
        tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{cls.port}/json"))
        cdp = CDPSession(await connect_ws(next(t for t in tabs if t["type"] == "page")["webSocketDebuggerUrl"]))
        ev = lambda e: cdp.send("Runtime.evaluate", {"expression": e, "returnByValue": True, "awaitPromise": True})  # noqa: E731
        await cdp.send("Page.enable")
        await cdp.send("Page.navigate", {"url": f"http://127.0.0.1:{cls.main.server_address[1]}/fixture.html?xp={cls.cross.server_address[1]}&xo=/xo.png"})
        for _ in range(80):
            await asyncio.sleep(0.25)
            if (await ev("window.fixtureReady&&fixtureReady()"))["result"].get("value"):
                break
        await ev("window.__FRONTIER_DEBUG__=true;window.__FRONTIER_OBS_ENDPOINT__='/x/observation'")
        await ev(observation_assets.hud_bundle())
        return (await ev(PROBE))["result"].get("value")

    def test_dialog_has_one_attach_menu_right_after_pick_that_opens_upward(self):
        self.assertEqual((self.out["menus"], self.out["afterPick"], self.out["openUp"]), (1, "pick", True), self.out)

    def test_menu_item_click_closes_the_menu_and_queues_a_pending_shot(self):
        self.assertTrue(self.out["closedAfterClick"], self.out)
        self.assertEqual((self.out["pending"], self.out["chips"], self.out["screenshotPosts"]), (1, 1, 0), self.out)
        self.assertIn("uploads when you Log", self.out["status"])


if __name__ == "__main__":
    unittest.main()
