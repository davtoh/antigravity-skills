#!/usr/bin/env python3
"""OBS-008 / OBS-003: one Attach menu in the expanded card and the dialog; one Link New per card (Node VM; skips without `node`)."""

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

DRIVER = ROOT / "tests" / "fixtures" / "hud" / "attach_menu_driver.js"


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestAttachMenu(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as td:
            bundle = Path(td).resolve() / "bundle.js"
            bundle.write_text(observation_assets.hud_bundle(), encoding="utf-8")
            proc = subprocess.run(["node", str(DRIVER), str(bundle)], capture_output=True, text=True, encoding="utf-8", timeout=30)
        assert proc.returncode == 0, proc.stderr
        cls.out = json.loads(proc.stdout)

    def test_expanded_card_has_one_attach_menu_and_no_loose_capture_buttons(self):
        card = self.out["card"]
        self.assertEqual(card["menus"], 1)
        self.assertEqual(card["inMenu"], ["attach-pick", "capture", "capture-full"])
        self.assertEqual(card["loose"], 0)
        self.assertTrue(card["pickLabel"])
        self.assertEqual(card["closedMenus"], 0)

    def test_expanded_card_keeps_only_the_header_link_new(self):
        self.assertEqual(self.out["card"]["linkNew"], 1)

    def test_dialog_menu_offers_capture_picked_and_full_page(self):
        html = self.out["dialogMenu"]
        self.assertIn('data-attach-menu="a"', html)
        self.assertIn('data-a="att-cap"', html)
        self.assertIn('data-a="att-full"', html)
        self.assertNotIn("data-da=", html)

    def test_dialog_capture_without_pick_says_pick_first_and_captures_nothing(self):
        self.assertRegex(self.out["noPick"]["says"], r"^Pick an element first")
        self.assertEqual((self.out["noPick"]["posts"], self.out["noPick"]["pending"]), (0, 0))

    def test_new_observation_queues_shots_with_chips_until_log(self):
        self.assertEqual(self.out["queued"]["posts"], 0)
        self.assertEqual(self.out["queued"]["pending"], 1)
        self.assertIn("uploads when you Log", self.out["queued"]["says"])
        self.assertEqual(self.out["queuedChips"], {"chips": 1, "drop": 1, "inCoreChips": 0})

    def test_x_drops_a_pending_shot(self):
        self.assertEqual(self.out["afterDrop"], 1)

    def test_log_uploads_pending_shots_to_the_new_id(self):
        logged = self.out["logged"]
        self.assertEqual(logged["id"], "OBS-009")
        self.assertEqual(logged["posts"], ["POST /api/diagnostics/observations/OBS-009/screenshot"])
        self.assertEqual(logged["pending"], 0)
        self.assertEqual(logged["says"], "Saved OBS-009 with 1 shot")

    def test_dialog_opened_for_edit_uploads_straight_to_that_id(self):
        edit = self.out["edit"]
        self.assertEqual(edit["posts"], ["POST /api/diagnostics/observations/OBS-001/screenshot"])
        self.assertEqual(edit["pending"], 0)
        self.assertEqual(edit["says"], "Captured 1 for OBS-001 (tier 1)")

    def test_opening_another_observation_parks_queued_shots_and_says_so(self):
        self.assertEqual(self.out["parkOnOpen"]["pending"], 0)
        self.assertEqual(self.out["parkOnOpen"]["says"], "Editing OBS-002 (parked your unsaved card: Save or Cancel brings it back)")
        self.assertEqual(self.out["parkOnOpen"]["chips"], 0)
        self.assertEqual(self.out["parkOnOpen"]["restored"], 1)

    def test_capture_finishing_after_open_is_discarded_not_queued(self):
        race = self.out["race"]
        self.assertRegex(race["says"], r"^Discarded capture")
        self.assertEqual((race["pending"], race["posts"]), (0, 0))

    def test_shots_alone_can_be_logged(self):
        self.assertEqual(self.out["shotsOnly"], {"http": 201, "message": "[shots] 1 screenshot", "posts": 1, "pending": 0})


if __name__ == "__main__":
    unittest.main()
