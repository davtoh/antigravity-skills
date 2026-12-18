#!/usr/bin/env python3
"""OBS-006: HUD Capture with no picked element says so (jsdom-free: runs the bundle in a Node VM; skips without `node`)."""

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

DRIVER = ROOT / "tests" / "fixtures" / "hud" / "capture_guard_driver.js"


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestCaptureWithoutPickedElement(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as td:
            bundle = Path(td).resolve() / "bundle.js"
            bundle.write_text(observation_assets.hud_bundle(), encoding="utf-8")
            proc = subprocess.run(["node", str(DRIVER), str(bundle)], capture_output=True, text=True, encoding="utf-8", timeout=30)
        assert proc.returncode == 0, proc.stderr
        cls.out = json.loads(proc.stdout)

    def test_capture_without_pick_reports_pick_first_and_sends_nothing(self):
        self.assertEqual(len(self.out["noPickSays"]), 1)
        self.assertRegex(self.out["noPickSays"][0], r"^Pick an element first")
        self.assertEqual(self.out["noPickFetches"], 0)

    def test_capture_result_without_pick_is_the_same_message(self):
        self.assertEqual(self.out["noPickResult"]["http"], 0)
        self.assertRegex(self.out["noPickResult"]["message"], r"^Pick an element first")

    def test_picked_but_missing_element_keeps_the_navigate_message(self):
        self.assertRegex(self.out["missingResult"]["message"], r"not found on this page \(navigate to /p\)")

    def test_full_page_does_not_need_a_pick(self):
        self.assertEqual(self.out["fullStarts"], "Capturing...")

    def test_drawer_reports_an_unresolved_item_instead_of_acting_silently(self):
        self.assertEqual(len(self.out["unresolvedSays"]), 1)
        self.assertRegex(self.out["unresolvedSays"][0], r"^Observation not found in the list")


if __name__ == "__main__":
    unittest.main()
