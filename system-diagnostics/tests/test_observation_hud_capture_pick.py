#!/usr/bin/env python3
"""OBS-032 (D3): Capture picked shoots only the picks that have no shot yet, sends each shot's selector, and says what it skipped.

Drawer card and dialog (runs the bundle in a Node VM with H.capture stubbed; skips without `node`).
"""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import observation_assets  # noqa: E402

DRIVER = ROOT / "tests" / "fixtures" / "hud" / "capture_pick_driver.js"
NOTHING_NEW = "Nothing new to capture: all 2 picked elements already have a shot. Pick another element, or remove its shot and Save first"


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestCapturePickedSkipsShotPicks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as td:
            bundle = Path(td).resolve() / "bundle.js"
            bundle.write_text(observation_assets.hud_bundle(), encoding="utf-8")
            proc = subprocess.run(["node", str(DRIVER), str(bundle)], capture_output=True, text=True, encoding="utf-8", timeout=30)
        assert proc.returncode == 0, proc.stderr
        cls.out = json.loads(proc.stdout)

    def test_first_capture_shoots_both_and_uploads_their_selectors(self):
        first = self.out["first"]
        self.assertEqual((first["shot"], first["posts"]), (["a", "b"], ["#a", "#b"]))
        self.assertEqual(first["said"][-1], "Captured 2 for OBS-001 (tier 1)")

    def test_second_click_on_the_same_picks_shoots_nothing_and_says_so(self):
        self.assertEqual(self.out["again"], {"said": [NOTHING_NEW], "shot": [], "posts": []})

    def test_a_third_pick_is_the_only_one_shot(self):
        third = self.out["third"]
        self.assertEqual((third["shot"], third["posts"]), (["c"], ["#c"]))
        self.assertEqual(third["said"][0], "Capturing 1 new of 3 picked...")
        self.assertEqual(third["said"][-1], "Captured 1 for OBS-001 (tier 1); skipped 2 already shot")

    def test_old_shot_without_a_selector_never_blocks(self):
        self.assertEqual(self.out["oldShot"]["shot"], ["a"])

    def test_shot_marked_for_removal_no_longer_counts(self):
        self.assertEqual(self.out["marked"]["shot"], ["a"])

    def test_selector_longer_than_the_store_cap_still_matches(self):
        said = "Nothing new to capture: the picked element already has a shot. Pick another element, or remove its shot and Save first"
        self.assertEqual(self.out["longSel"], {"said": [said], "shot": [], "posts": []})

    def test_full_page_is_unchanged(self):
        self.assertEqual(self.out["full"], {"shot": ["page"], "posts": [None]})

    def test_agent_requests_shoot_what_they_asked_for(self):
        self.assertEqual(self.out["request"], {"shot": ["a"], "selector": "#a"})

    def test_missing_pick_names_the_other_site_and_never_claims_this_is_the_page(self):
        other, here, unknown = self.out["missing"]
        self.assertIn("navigate to https://a.example.test/)", other)
        self.assertIn("it may only show while hovered", here)
        self.assertEqual(unknown, here)

    def test_dialog_new_counts_queued_shots(self):
        d = self.out["dialogNew"]
        self.assertEqual((d["first"], d["again"]), ("Captured 2 (tier 1,1): uploads when you Log", NOTHING_NEW))
        self.assertEqual((d["shot"], d["queued"]), (["a", "b"], ["#a", "#b"]))

    def test_dialog_edit_counts_stored_shots(self):
        d = self.out["dialogEdit"]
        self.assertEqual(d, {"says": "Captured 1 for OBS-001 (tier 1); skipped 1 already shot", "shot": ["b"], "posts": ["#b"]})


if __name__ == "__main__":
    unittest.main()
