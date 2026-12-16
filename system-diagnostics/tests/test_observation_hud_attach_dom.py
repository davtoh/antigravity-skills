#!/usr/bin/env python3
"""Chrome-gated OBS-008 check in a real DOM: the dialog's Attach menu sits after Pick, a menu click closes it, and a
Full page capture in a new observation shows a pending chip without posting. Open then Save by real clicks restores the parked card (OBS-011). Runs the real bundle; skips without Chrome."""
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

PROBE = """(async () => { const H = window.__FRONTIER_HUD__, p = H.panelEl, posts = [];
  H.rawFetch = (url, opts) => { posts.push((opts.method || 'GET') + ' ' + url); return Promise.resolve({ status: 200, json: () => Promise.resolve({ observations: [] }) }); };
  const menu = p.querySelector('details[data-attach-menu="a"]'), prev = menu && menu.previousElementSibling;
  menu.open = true; const list = menu.querySelector('.fh-menu-list'), card = p.querySelector('[data-a=card]'); card.hidden = false;
  const up = list.getBoundingClientRect().bottom <= menu.querySelector('summary').getBoundingClientRect().top + 1;
  menu.querySelector('[data-a=att-full]').click();
  for (let i = 0; i < 100 && !H.pendingShots.length; i++) await new Promise(r => setTimeout(r, 50));
  const first = { pending: H.pendingShots.length, chips: p.querySelectorAll('[data-a=pending-shots] [data-a=pending-shot]').length, status: p.querySelector('[data-a=status]').textContent,
    screenshotPosts: posts.filter(s => /screenshot/.test(s)).length };
  const msg = p.querySelector('[data-a=msg]'), wait = () => new Promise(r => setTimeout(r, 100)); msg.value = 'unsaved card';
  H.openInComposer({ id: 'OBS-001', kind: 'note', message: 'stored', elements: [{ selector: '#a' }, { selector: '#b' }], screenshots: [1, 2, 3, 4, 5].map(n => ({ n, tier: 1, path: 'p' })) });
  const row = p.querySelector('[data-a=saved-shots]'), seven = [p.querySelectorAll('[data-a=chips] [data-a=remove-pick]').length, row.querySelectorAll('[data-da=remove-shot]').length];
  row.querySelector('[data-da=remove-shot]').click(); await wait();
  p.querySelector('[data-a=log]').click(); await wait();
  const parked = { seven, deletes: posts.filter(s => /^DELETE/.test(s)).length, msg: msg.value, pending: H.pendingShots.length, editing: H.editingId };
  return { parked, menus: p.querySelectorAll('details.fh-menu').length, afterPick: prev && prev.getAttribute('data-a'), openUp: up,
    closedAfterClick: !menu.open, ...first }; })()"""


@unittest.skipUnless(_chrome_available(), "Chrome/Chromium not available")
class HudAttachDom(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.main, cls.cross = _serve(False), _serve(True)
        cls.profile = Path(tempfile.mkdtemp()).resolve()
        cls.proc = subprocess.Popen(
            [find_chrome_executable(), "--headless=new", "--remote-debugging-port=0", f"--user-data-dir={cls.profile}",
             "--no-first-run", "--hide-scrollbars", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        cls.port = wait_debug_port(cls.profile, cls.proc)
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

    def test_open_lists_stored_shots_and_the_save_button_restores_the_parked_card(self):
        self.assertEqual(self.out["parked"], {"seven": [2, 5], "deletes": 1, "msg": "unsaved card", "pending": 1, "editing": None}, self.out)


if __name__ == "__main__":
    unittest.main()
