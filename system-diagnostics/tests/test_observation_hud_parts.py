#!/usr/bin/env python3
"""A recording in parts (OBS-052) in the HUD: when a part closes, when the recording stops, and how the parts are saved. Node VM (skips without `node`)."""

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

DRIVER = ROOT / "tests" / "fixtures" / "hud" / "record_parts_driver.js"
REASON = "an observation holds at most 10 traces"


class DriverCase(unittest.TestCase):
    """Runs the driver once per class; holds no tests itself."""

    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as td:
            bundle = Path(td).resolve() / "bundle.js"
            bundle.write_text(observation_assets.hud_bundle(), encoding="utf-8")
            proc = subprocess.run(["node", str(DRIVER), str(bundle)], capture_output=True, text=True, encoding="utf-8", timeout=60)
        assert proc.returncode == 0, proc.stderr
        cls.out = json.loads(proc.stdout)


def part(rid, n, count, first, full=False):
    return {"id": rid if n == 1 else f"{rid}-p{n}", "group": rid, "part": n, "n": count, "first": first, "full": full}


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestRecordingInParts(DriverCase):
    def test_fifty_events_are_one_trace_as_before(self):
        fifty = self.out["fifty"]
        self.assertEqual((fifty["keys"], fifty["stored"]), (["id", "timeline", "window"], ["recording_id", "timeline", "window"]))
        self.assertEqual((fifty["says"], fifty["writes"]), ("Stopped ID (50 events)", ["POST ID"]))

    def test_event_51_opens_part_two(self):
        two = self.out["two"]
        self.assertEqual(two["shape"], [part(two["id"], 1, 50, "#b0"), part(two["id"], 2, 1, "/app/x")])
        self.assertTrue(two["later"], "t counts from the first Record")
        self.assertTrue(two["sameStart"] and two["stopped"])
        self.assertEqual(two["types"], ["click", "network", "console", "nav"])
        self.assertEqual(two["says"], f"Stopped {two['id']} (51 events in 2 parts)")

    def test_while_recording_the_id_and_the_count_are_of_the_whole_recording(self):
        self.assertEqual(self.out["live"], {"header": True, "recordingId": True, "button": "Stop (51)", "chip": True})

    def test_event_251_stops_the_recording_and_says_so(self):
        full = self.out["full"]
        self.assertEqual((full["still"], full["after"], full["restored"]), (True, False, True))
        self.assertEqual(full["shape"], [part(full["id"], n, 50, f"#b{(n - 1) * 50}", n == 5) for n in range(1, 6)])
        self.assertEqual((full["last"], full["total"]), ("#b249", 250))
        self.assertIn(f"Stopped {full['id']} (250 events in 5 parts)", full["says"])
        self.assertIn("recording is full", full["says"])

    def test_the_next_recording_starts_clean(self):
        following = self.out["full"]["next"]
        self.assertEqual((following["n"], following["first"], following["full"], "group" in following), (1, "#fresh", False, False))

    def test_clicks_of_earlier_parts_and_the_last_click_get_their_timing(self):
        timing = self.out["timing"]
        self.assertEqual((timing["first"], timing["last"]), ("/app/early", "/app/late"))
        self.assertEqual(timing["windows"], [["resource"]] * 5)

    def test_the_menu_says_when_it_stops(self):
        self.assertIn("Keeps up to 250 events, saved in parts of 50. Then it stops and says so", self.out["menu"])


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestSavingParts(DriverCase):
    def test_one_trace_per_request(self):
        two = self.out["two"]
        rid = two["id"]
        self.assertEqual(two["writes"], [f"POST {rid}", f"PATCH {rid}-p2"])
        self.assertEqual(two["stored"], two["shape"])
        self.assertEqual((two["message"], two["left"], two["saved"]), (f"[trace] {rid} (51 events in 2 parts)", [], "Saved OBS-001"))

    def test_a_refused_part_is_named_and_kept_with_the_ones_after_it(self):
        got = self.out["refused"]
        rid = got["id"]
        left = [f"{rid}-p3", f"{rid}-p4"]
        self.assertEqual((got["http"], got["stored"], got["pending"], got["draft"]), (201, [rid, f"{rid}-p2"], left, left))
        self.assertEqual((got["editing"], got["msg"], got["picks"], got["chips"]), ("OBS-001", "my note", ["#a"], [50, 50]))
        self.assertEqual(got["says"], f"Saved OBS-001, not saved: {', '.join(left)}: {REASON}. Kept here, Save tries again")
        again = self.out["retryFails"]
        self.assertEqual((again["pending"], again["editing"]), (left, "OBS-001"))
        self.assertIn(REASON, again["says"])

    def test_the_retry_sends_only_what_is_left(self):
        rid = self.out["refused"]["id"]
        self.assertEqual(self.out["retry"], {"writes": [f"PATCH {rid}-p3", f"PATCH {rid}-p4"], "stored": [1, 2, 3, 4], "pending": [], "editing": None, "entries": 1})

    def test_an_edit_names_the_parts_that_did_not_arrive(self):
        edit = self.out["edit"]
        left = [f"{edit['id']}-p2", f"{edit['id']}-p3"]
        self.assertEqual((edit["pending"], edit["editing"]), (left, "OBS-001"))
        self.assertIn(f"not saved: {', '.join(left)}: Failed to fetch", edit["says"])

    def test_a_parked_card_waits_for_the_retry(self):
        self.assertEqual(self.out["parked"], {"editing": "OBS-002", "pending": 1, "msg": "new", "back": "parked words"})

    def test_the_same_note_twice_keeps_both_recordings(self):
        same = self.out["same"]
        self.assertEqual((same["entries"], same["stored"], same["says"]), (1, same["want"], "Updated OBS-001"))

    def test_a_full_observation_refuses_and_the_recording_stays(self):
        full = self.out["sameFull"]
        self.assertEqual((full["pending"], full["editing"]), ([full["c"]], "OBS-001"))
        self.assertIn(REASON, full["says"])

    def test_a_reload_between_two_parts_keeps_the_rest(self):
        self.assertEqual(self.out["reload"], {"atThird": [3], "after": None})

    def test_log_and_start_linked_waits_for_the_missing_part(self):
        link = self.out["link"]
        self.assertEqual((link["editing"], link["related"]), ("OBS-001", 0))
        self.assertIn(f"not saved: {link['id']}-p2", link["says"])


if __name__ == "__main__":
    unittest.main()
