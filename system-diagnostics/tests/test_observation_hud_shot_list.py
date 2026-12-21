#!/usr/bin/env python3
"""OBS-007 (UI half): the drawer lists every shot; its x marks one and deleteShot removes it on Save (runs the bundle in a Node VM; skips without `node`)."""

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

DRIVER = ROOT / "tests" / "fixtures" / "hud" / "shot_list_driver.js"


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestDrawerShotList(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as td:
            bundle = Path(td).resolve() / "bundle.js"
            bundle.write_text(observation_assets.hud_bundle(), encoding="utf-8")
            proc = subprocess.run(["node", str(DRIVER), str(bundle)], capture_output=True, text=True, encoding="utf-8", timeout=30)
        assert proc.returncode == 0, proc.stderr
        cls.out = json.loads(proc.stdout)

    def test_second_capture_adds_a_thumbnail_instead_of_replacing_the_first(self):
        thumbs = self.out["thumbsAfterTwo"]
        self.assertEqual(sorted(thumbs), ["1", "2"])
        self.assertNotEqual(thumbs["1"], thumbs["2"])

    def test_open_card_lists_every_shot_with_tier_badge_thumbnail_and_x(self):
        self.assertEqual(self.out["open"], {"chips": 3, "thumbs": 2, "xs": 3, "tiers": "2/1", "noImage": 1, "x2": True})

    def test_closed_card_lists_shots_without_delete_buttons(self):
        self.assertEqual(self.out["closed"], {"chips": 3, "xs": 0})

    def test_no_shots_renders_nothing(self):
        self.assertEqual(self.out["none"], "")

    def test_x_sends_nothing_until_save(self):
        self.assertEqual(self.out["xCalls"], [])

    def test_delete_shot_calls_the_route_and_drops_that_thumbnail(self):
        self.assertEqual(self.out["deleteCalls"], ["DELETE /api/diagnostics/observations/OBS-001/screenshot/1"])
        self.assertEqual(self.out["thumbsAfterDelete"], ["2"])
        self.assertEqual(self.out["deleteHttp"], 200)

    def test_failed_delete_shot_says_why_and_keeps_the_thumbnail(self):
        self.assertEqual(self.out["failSays"], "404: no such screenshot")
        self.assertEqual(self.out["thumbsAfterFail"], ["2"])


if __name__ == "__main__":
    unittest.main()
