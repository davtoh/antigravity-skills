#!/usr/bin/env python3
"""Chrome-gated check in a real DOM: the dialog row is flat with no History (D6), the pill says Close Observation while open (OBS-026),
a Full page capture in a new observation shows a pending chip without posting, and 5 stored shots show advice and hold a 6th (D5). Open then Save by real clicks restores the parked card (OBS-011). Runs the real bundle; skips without Chrome."""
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
from cdp_chrome import find_chrome_executable  # noqa: E402
from _cdp_page import run_on_page, stop_servers  # noqa: E402
from test_observation_hud_capture import _chrome_available, _serve, wait_debug_port  # noqa: E402

PROBE = """(async () => { const H = window.__FRONTIER_HUD__, p = H.panelEl, posts = [];
  H.rawFetch = (url, opts) => { posts.push((opts.method || 'GET') + ' ' + url); return Promise.resolve({ status: 200, json: () => Promise.resolve({ observations: [] }) }); };
  const toggle = p.querySelector('[data-a=toggle]'), labels = [toggle.textContent];
  toggle.click(); labels.push(toggle.textContent, toggle.title);
  const row = [...p.querySelector('[data-a=pick]').parentElement.children].map(b => b.getAttribute('data-a') || (b.hasAttribute('data-rec-menu') ? 'rec-menu' : null));
  p.querySelector('[data-a=att-full]').click();
  for (let i = 0; i < 100 && !H.pendingShots.length; i++) await new Promise(r => setTimeout(r, 50));
  const first = { pending: H.pendingShots.length, chips: p.querySelectorAll('[data-a=pending-shots] [data-a=pending-shot]').length, status: p.querySelector('[data-a=status]').textContent,
    screenshotPosts: posts.filter(s => /screenshot/.test(s)).length, advice: p.querySelector('[data-a=shot-advice]').hidden };
  const msg = p.querySelector('[data-a=msg]'), wait = () => new Promise(r => setTimeout(r, 100)); msg.value = 'unsaved card';
  H.openInComposer({ id: 'OBS-001', kind: 'note', message: 'stored', elements: [{ selector: '#a' }, { selector: '#b' }], screenshots: [1, 2, 3, 4, 5].map(n => ({ n, tier: 1, path: 'p' })) });
  const adv = p.querySelector('[data-a=shot-advice]'), full = { advice: adv.hidden ? '' : adv.textContent, link: !!adv.querySelector('[data-a=shot-link]') };
  p.querySelector('[data-a=att-full]').click(); await wait();
  full.warn = p.querySelector('[data-a=status]').textContent; full.posts = posts.filter(s => /^POST .*screenshot/.test(s)).length; /* the previews of an open card are GETs (OBS-037) */
  const saved = p.querySelector('[data-a=saved-shots]'), seven = [p.querySelectorAll('[data-a=chips] [data-a=remove-pick]').length, saved.querySelectorAll('[data-da=remove-shot]').length];
  saved.querySelector('[data-da=remove-shot]').click(); await wait();
  p.querySelector('[data-a=log]').click(); await wait();
  const parked = { seven, deletes: posts.filter(s => /^DELETE/.test(s)).length, msg: msg.value, pending: H.pendingShots.length, editing: H.editingId };
  return { parked, labels, row, full, menus: p.querySelectorAll('[data-a=card] details.fh-menu:not([data-rec-menu])').length, history: !!p.querySelector('[data-a=drawer]'), ...first }; })()"""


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
        try:
            cls.out = run_on_page(cls.port, cls._probe)
        except BaseException:  # tearDownClass does not run when setUpClass fails, so stop Chrome here
            cls.tearDownClass()
            raise

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        cls.proc.wait(timeout=15)
        stop_servers(cls.main, cls.cross)
        shutil.rmtree(cls.profile, ignore_errors=True)

    @classmethod
    async def _probe(cls, cdp):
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

    def test_dialog_row_is_flat_and_history_is_gone(self):
        # The only menu in the dialog row is the approved Record options menu (OBS-020); no Attach menu there (D6).
        self.assertEqual(self.out["row"], ["pick", "rec", "rec-menu", "att-cap", "att-full", "att-upload"], self.out)
        self.assertEqual((self.out["menus"], self.out["history"]), (0, False), self.out)

    def test_toggle_says_close_while_the_dialog_is_open(self):
        self.assertEqual(self.out["labels"][:2], ["Log Observation", "Close Observation"], self.out)
        self.assertIn("draft stays", self.out["labels"][2])

    def test_full_page_click_queues_a_pending_shot_without_advice(self):
        self.assertEqual((self.out["pending"], self.out["chips"], self.out["screenshotPosts"], self.out["advice"]), (1, 1, 0, True), self.out)
        self.assertIn("uploads when you Log", self.out["status"])

    def test_five_shots_show_advice_and_a_sixth_needs_a_second_click(self):
        full = self.out["full"]
        self.assertTrue(full["advice"].startswith("5 of 5 shots"), full)
        self.assertTrue(full["link"], full)
        self.assertTrue(full["warn"].startswith("Only 5 shots are kept"), full)
        self.assertEqual(full["posts"], 0, full)

    def test_open_lists_stored_shots_and_the_save_button_restores_the_parked_card(self):
        self.assertEqual(self.out["parked"], {"seven": [2, 5], "deletes": 1, "msg": "unsaved card", "pending": 1, "editing": None}, self.out)

if __name__ == "__main__":
    unittest.main()
