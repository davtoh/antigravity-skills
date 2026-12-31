#!/usr/bin/env python3
"""OBS-008 / OBS-003: one Attach menu in the expanded card, flat capture buttons in the dialog (D6), shot advice (D5); one Link New per card (Node VM; skips without `node`)."""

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


class _AttachMenuBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if cls is _AttachMenuBase:
            return
        with tempfile.TemporaryDirectory() as td:
            bundle = Path(td).resolve() / "bundle.js"
            bundle.write_text(observation_assets.hud_bundle(), encoding="utf-8")
            proc = subprocess.run(["node", str(DRIVER), str(bundle)], capture_output=True, text=True, encoding="utf-8", timeout=30)
        assert proc.returncode == 0, proc.stderr
        cls.out = json.loads(proc.stdout)


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestAttachMenu(_AttachMenuBase):

    def test_expanded_card_has_one_attach_menu_and_no_loose_capture_buttons(self):
        card = self.out["card"]
        self.assertEqual(card["menus"], 1)
        self.assertEqual(card["inMenu"], ["attach-pick", "capture", "capture-full", "attach-file", "attach-trace"])
        self.assertEqual(card["loose"], 0)
        self.assertEqual(card["looseTrace"], 0)  # OBS-025: Attach > Trace only, no standalone Attach Trace button
        self.assertTrue(card["pickLabel"])
        self.assertEqual(card["closedMenus"], 0)

    def test_expanded_card_keeps_only_the_header_link_new(self):
        self.assertEqual(self.out["card"]["linkNew"], 1)

    def test_dialog_has_flat_capture_buttons_no_menu_and_no_history(self):
        html = self.out["dialogMarkup"]
        self.assertIn('data-a="att-cap"', html)
        self.assertIn('data-a="att-full"', html)
        self.assertNotIn("data-attach-menu", html)
        self.assertNotIn('data-a="drawer"', html)
        self.assertNotIn("History", html)

    def test_bar_and_log_buttons_have_titles(self):
        html = self.out["dialogMarkup"]
        for action in ("drawer-quick", "toggle", "log"):
            self.assertRegex(html, r'data-a="%s" title="[^"]+"' % action)

    def test_toggle_says_close_while_open_and_log_when_closed(self):
        self.assertEqual(self.out["toggle"][0], "Close Observation")
        self.assertIn("draft stays", self.out["toggle"][1])
        self.assertEqual(self.out["toggle"][2], "Log Observation")

    def test_card_advises_a_linked_observation_from_the_fourth_shot(self):
        advice = self.out["cardAdvice"]
        self.assertEqual(advice["three"], "")
        self.assertTrue(advice["four"].startswith("4 of 5 shots"), advice)
        self.assertEqual(advice["dismissed"], "")

    def test_capture_over_the_cap_needs_a_second_click(self):
        warn = self.out["warn"]
        self.assertTrue(warn["first"].startswith("Only 5 shots are kept"), warn)
        self.assertEqual((warn["again"], warn["underCap"]), ("", ""))
        self.assertTrue(warn["pickedOver"].endswith("start a linked observation"), warn)
        self.assertNotIn("oldest 1", warn["pickedOver"])
        self.assertTrue(warn["modeSwap"], warn)

    def test_shot_picked_between_full_page_clicks_keeps_warnings_in_step(self):
        self.assertEqual(self.out["mixed"], ["CAP. BIG", "CAP", "CAP. BIG", ""])

    def test_card_counts_shots_still_uploading(self):
        self.assertEqual(self.out["uploading"]["n"], 1)
        self.assertTrue(self.out["uploading"]["says"].startswith("Only 5 shots are kept"), self.out["uploading"])

    def test_log_and_link_leaves_a_restored_parked_card_unlinked(self):
        self.assertEqual(self.out["parkedLink"]["related"], [])
        self.assertIn("use Link New on OBS-009", self.out["parkedLink"]["says"])


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestAttachMenuQueueAndShots(_AttachMenuBase):
    def test_dialog_advice_and_sixth_shot_confirmation(self):
        self.assertEqual(self.out["dialogAdvice"], {"hidden": False, "link": 1, "label": True})
        self.assertEqual(self.out["sixth"], {"first": self.out["sixth"]["first"], "pending": 5, "after": 6})
        self.assertTrue(self.out["sixth"]["first"].startswith("Only 5 shots are kept"))

    def test_log_and_start_linked_logs_then_opens_a_follow_up(self):
        self.assertEqual(self.out["logAndLink"], {"related": ["OBS-009"], "msg": "Follow-up to OBS-009: ", "open": True, "posted": 1})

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
