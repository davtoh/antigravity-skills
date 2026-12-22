#!/usr/bin/env python3
"""OBS-031 Delete on Save: the x on a stored shot marks it; Save sends the DELETE, Cancel or closing the card keeps the shot.

Drawer card and dialog saved-shots row (runs the bundle in a Node VM; skips without `node`).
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

DRIVER = ROOT / "tests" / "fixtures" / "hud" / "shot_remove_driver.js"
DEL = "DELETE /observations/OBS-001/screenshot/"
PATCH = "PATCH /observations/OBS-001"
FAIL_NOTE = "Not deleted, still stored: shot 2 (500: disk busy)"


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestShotRemoveOnSave(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as td:
            bundle = Path(td).resolve() / "bundle.js"
            bundle.write_text(observation_assets.hud_bundle(), encoding="utf-8")
            proc = subprocess.run(["node", str(DRIVER), str(bundle)], capture_output=True, text=True, encoding="utf-8", timeout=30)
        assert proc.returncode == 0, proc.stderr
        cls.out = json.loads(proc.stdout)

    def test_drawer_x_strikes_the_chip_offers_undo_and_sends_nothing(self):
        mark = self.out["drawerMark"]
        self.assertEqual((mark["struck"], mark["undo"], mark["xs"], mark["saveStar"], mark["sent"]), (1, 1, 2, True, []), mark)
        self.assertEqual(mark["says"], "Shot 2 will be deleted from OBS-001 when you Save (Undo keeps it)")

    def test_drawer_closing_the_card_keeps_the_shot(self):
        self.assertEqual(self.out["drawerClose"], {"removed": [], "sent": []})

    def test_drawer_save_deletes_both_marked_shots_then_patches(self):
        self.assertEqual(self.out["drawerSave"], {"sent": [DEL + "1", DEL + "3", PATCH], "says": "Updated OBS-001", "removed": []})

    def test_drawer_undo_then_save_deletes_nothing(self):
        self.assertEqual(self.out["drawerUndoList"], {"struck": 0, "says": "Kept shot 2 of OBS-001"})
        self.assertEqual(self.out["drawerUndo"], [PATCH])

    def test_drawer_failed_delete_is_named_and_the_edits_still_save(self):
        fail = self.out["drawerFail"]
        self.assertEqual(fail["sent"], [DEL + "1", DEL + "2", PATCH])
        self.assertEqual(fail["says"], "Updated OBS-001. " + FAIL_NOTE)
        self.assertEqual(fail["removed"], [])

    def test_dialog_x_strikes_the_chip_and_sends_nothing(self):
        mark = self.out["dialogMark"]
        self.assertEqual((mark["struck"], mark["undo"], mark["sent"]), (1, 1, []), mark)
        self.assertEqual(mark["says"], "Shot 1 will be deleted from OBS-001 when you Save (Undo keeps it)")

    def test_dialog_cancel_edit_keeps_the_shot(self):
        self.assertEqual(self.out["dialogCancel"], {"removed": [], "sent": []})

    def test_dialog_refused_save_deletes_nothing_and_keeps_the_mark(self):
        self.assertEqual(self.out["dialogRefused"], {"removed": [1], "sent": []})

    def test_dialog_save_deletes_only_what_is_still_marked(self):
        self.assertEqual(self.out["dialogSave"], {"sent": [DEL + "3", PATCH], "says": "Saved OBS-001", "removed": []})

    def test_dialog_failed_delete_is_named_and_the_edits_still_save(self):
        self.assertEqual(self.out["dialogFail"], {"sent": [DEL + "2", PATCH], "says": "Saved OBS-001. " + FAIL_NOTE, "err": "fh-status err"})

    def test_failed_save_names_both_failures_and_unstrikes_the_chips(self):
        note = "Save failed (500): boom. Not deleted, still stored: shot 1 (500: disk busy)"
        for key in ("dialogPatchFail", "drawerPatchFail"):
            self.assertEqual(self.out[key], {"sent": [DEL + "1", PATCH], "says": note, "struck": 0, "removed": []}, key)


if __name__ == "__main__":
    unittest.main()
