#!/usr/bin/env python3
"""OBS-010 / OBS-011: Open parks the unsaved card and lists stored screenshots (runs the bundle in a Node VM; skips without `node`)."""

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

DRIVER = ROOT / "tests" / "fixtures" / "hud" / "parking_driver.js"
CARD = {"id": None, "msg": "my unsaved card", "kind": "idea", "links": ["OBS-007"], "picks": ["#a", "#b"], "traces": ["rec-1"], "shots": 1}


class DriverCase(unittest.TestCase):
    """Runs the driver once per class; holds no tests itself."""

    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as td:
            bundle = Path(td).resolve() / "bundle.js"
            bundle.write_text(observation_assets.hud_bundle(), encoding="utf-8")
            proc = subprocess.run(["node", str(DRIVER), str(bundle)], capture_output=True, text=True, encoding="utf-8", timeout=30)
        assert proc.returncode == 0, proc.stderr
        cls.out = json.loads(proc.stdout)


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestParking(DriverCase):
    def test_open_parks_the_whole_card_and_says_so(self):
        self.assertEqual(self.out["before"], CARD)
        opened = self.out["opened"]
        self.assertEqual(opened["card"], {"id": "OBS-001", "msg": "first", "kind": "error", "links": [], "picks": [], "traces": [], "shots": 0})
        self.assertEqual(opened["says"], "Editing OBS-001 (parked your unsaved card: Save or Cancel brings it back)")
        self.assertEqual(opened["chips"], 0)

    def test_save_button_restores_the_card(self):
        self.assertEqual(self.out["afterSave"], {"card": CARD, "says": "Saved OBS-001. Restored your unsaved card", "chips": 1, "parked": None})

    def test_cancel_restores_the_card(self):
        self.assertEqual(self.out["afterCancel"], {"card": CARD, "says": "Edit cancelled. Restored your unsaved card"})

    def test_failed_save_keeps_the_edit_and_the_parked_card(self):
        failed = self.out["failedSave"]
        self.assertEqual((failed["card"]["id"], failed["card"]["msg"], failed["stillParked"]), ("OBS-001", "first", True))
        self.assertRegex(failed["says"], r"^Save failed \(500\)")

    def test_second_open_keeps_the_parked_card(self):
        self.assertEqual((self.out["secondOpen"]["id"], self.out["secondOpen"]["msg"]), ("OBS-002", "second"))
        self.assertEqual(self.out["secondOpenCancel"], CARD)

    def test_unsaved_changes_to_another_observation_are_parked_too(self):
        self.assertEqual(self.out["nestedOpen"]["msg"], "second")
        self.assertIn("parked your unsaved changes to OBS-001", self.out["nestedOpen"]["says"])
        self.assertEqual(self.out["nestedBack"], {"id": "OBS-001", "msg": "edited first", "says": "Edit cancelled. Restored your unsaved changes to OBS-001"})
        self.assertEqual(self.out["nestedEnd"], CARD)

    def test_reopening_the_same_observation_keeps_its_unsaved_changes(self):
        self.assertEqual(self.out["sameOpen"], {"msg": "edited first", "says": "Already editing OBS-001: kept your unsaved changes"})
        self.assertEqual(self.out["reopenParked"], {"id": "OBS-001", "msg": "edited first"})

    def test_open_and_cancel_wait_for_a_save_in_flight(self):
        self.assertEqual(self.out["openWhileSaving"], {"id": "OBS-001", "says": "Still saving: try again in a moment"})
        self.assertEqual(self.out["cancelWhileSaving"], "OBS-001")
        self.assertEqual(self.out["afterHeldSave"], CARD)

    def test_parked_card_survives_a_reload_and_lost_shots_are_reported(self):
        self.assertEqual(self.out["reloaded"], {"id": "OBS-001", "says": "Restored draft for OBS-001 (still parked: your unsaved card)", "hasPng": False})
        self.assertEqual(self.out["reloadCancel"]["card"], {**CARD, "shots": 0})
        self.assertEqual(self.out["reloadCancel"]["says"], "Edit cancelled. Restored your unsaved card (1 screenshot lost in the reload: capture again)")

    def test_clean_dialog_parks_nothing(self):
        self.assertEqual((self.out["cleanOpen"], self.out["cleanSecond"]), ("Editing OBS-001", "Editing OBS-002"))
        self.assertEqual((self.out["cleanCancel"]["says"], self.out["cleanCancel"]["card"]["msg"]), ("Edit cancelled", ""))


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestStoredShotsInDialog(DriverCase):
    def test_open_shows_every_element_and_stored_shot(self):
        self.assertEqual(self.out["seven"], {"elements": 2, "shots": 5, "xs": 5, "tier2": 1})

    def test_dialog_x_marks_one_stored_shot_and_ignores_drawer_clicks(self):
        self.assertEqual(self.out["drawerX"], {"calls": [], "marked": []})
        removed = self.out["removed"]
        self.assertEqual((removed["calls"], removed["shots"], removed["struck"]), ([], 5, 1), removed)
        self.assertEqual(removed["says"], "Shot 3 will be deleted from OBS-001 when you Save (Undo keeps it)")

    def test_stored_shots_follow_captures_reloads_and_cancel(self):
        self.assertEqual((self.out["captured"], self.out["shotsAfterReload"], self.out["shotsAfterCancel"]), (5, 5, ""))


if __name__ == "__main__":
    unittest.main()
