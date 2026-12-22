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


def _run(driver):
    with tempfile.TemporaryDirectory() as td:
        bundle = Path(td).resolve() / "bundle.js"
        bundle.write_text(observation_assets.hud_bundle(), encoding="utf-8")
        proc = subprocess.run(["node", str(driver), str(bundle)], capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestDrawerShotList(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = _run(DRIVER)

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


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestStoredPreviews(unittest.TestCase):
    """OBS-037: previews of stored shots come back from the store after a reload."""

    @classmethod
    def setUpClass(cls):
        cls.out = _run(DRIVER.with_name("shot_thumbs_driver.js"))

    def test_closed_card_asks_for_nothing(self):
        self.assertEqual(self.out["closed"], [])

    def test_open_card_asks_once_for_each_stored_shot_it_does_not_have(self):
        self.assertEqual(self.out["open"], ["GET OBS-001/screenshot/2"])
        self.assertEqual(self.out["loaded"], {"1": "data:image/png;base64,MINE", "2": "data:image/png;base64,QUJD"})

    def test_missing_file_is_asked_for_once_and_shows_no_preview(self):
        self.assertEqual((self.out["missing"], self.out["missingThumbs"]), (["GET OBS-002/screenshot/1"], {}))

    def test_unreachable_store_is_asked_again_on_the_next_draw(self):
        self.assertEqual((self.out["retried"], list(self.out["retriedThumbs"])), (2, ["1"]))

    def test_deleted_shot_drops_its_preview_even_when_it_arrives_late(self):
        self.assertEqual((self.out["afterDelete"], self.out["lateAfterDelete"]), ({}, {}))

    def test_reused_number_loads_the_new_picture(self):
        self.assertEqual(self.out["reused"], {"1": "data:image/png;base64,TkVX"})

    def test_answer_that_is_not_an_image_is_ignored(self):
        self.assertEqual(self.out["badType"], {})


if __name__ == "__main__":
    unittest.main()
