#!/usr/bin/env python3
"""OBS-020: Record options in one trace.

The HUD side runs the bundle in a Node VM (skips without `node`); the store side checks per-type limits and that old traces load unchanged.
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
import observation_routes as R  # noqa: E402
from observation_traces import TYPE_LIMITS, trim_timeline  # noqa: E402

DRIVER = ROOT / "tests" / "fixtures" / "hud" / "record_opts_driver.js"
ENV_ON = {"FRONTIER_DEBUG_OBSERVATIONS": "1"}
JSON_H = {"Content-Type": "application/json"}


def ev(t, kind, target="x", **extra):
    return dict({"t": t, "type": kind, "target": target}, **extra)


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestHudRecordOptions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as td:
            bundle = Path(td).resolve() / "bundle.js"
            bundle.write_text(observation_assets.hud_bundle(), encoding="utf-8")
            proc = subprocess.run(["node", str(DRIVER), str(bundle)], capture_output=True, text=True, encoding="utf-8", timeout=60)
        assert proc.returncode == 0, proc.stderr
        cls.out = json.loads(proc.stdout)

    def test_saved_options_load_and_junk_is_ignored(self):
        self.assertEqual(self.out["loaded"], {"click": True, "network": True, "console": True, "nav": False, "verbose": False, "perf": False})
        self.assertTrue(self.out["setOk"])
        self.assertTrue(self.out["saved"]["verbose"])

    def test_options_lock_while_recording(self):
        self.assertEqual(self.out["locked"], [True] * 5)
        self.assertFalse(self.out["lockedSet"])
        self.assertEqual(self.out["unlocked"], [False] * 5)

    def test_a_chatty_page_cannot_push_a_click_out(self):
        # 1 click, 60 errors, 20 requests, 1 click: once full, console (furthest over its 10) loses its oldest each time.
        self.assertEqual(self.out["counts"], {"click": 2, "console": 28, "fetch": 20})
        self.assertEqual((self.out["first"], self.out["last"]), ("#a", "#b"))
        self.assertEqual(self.out["consoleKept"], "boom 32")
        self.assertTrue(self.out["ordered"])

    def test_a_type_turned_off_is_not_kept_and_the_window_says_so(self):
        self.assertNotIn("nav", self.out["counts"])
        self.assertEqual(self.out["window"], {"types": ["click", "network", "console"], "levels": None})

    def test_network_has_method_and_failure_reason_never_a_body(self):
        self.assertEqual(self.out["net"], [
            {"target": "/app/bad", "method": "POST", "status": 500, "reason": None, "body": False},
            {"target": "/app/fail", "method": "GET", "status": 0, "reason": "abort", "body": False},
            {"target": "/app/down", "method": "GET", "status": 0, "reason": "network", "body": False},
            {"target": "/app/xhr", "method": "PUT", "status": 0, "reason": "timeout", "body": False},
        ])
        self.assertTrue(self.out["xhrHeader"])

    def test_console_warn_and_log_only_when_asked_and_restored_on_stop(self):
        self.assertEqual(self.out["errorLevel"], "error")
        self.assertTrue(self.out["warnUntouched"])
        self.assertEqual(self.out["levels"], ["warn", "log", "log"])
        self.assertEqual(self.out["oddArgs"], "ok")  # a Symbol or null-prototype argument never throws into the page
        self.assertEqual(self.out["verboseWindow"], ["error", "warn", "log"])
        self.assertTrue(self.out["restored"])

    def test_unhandled_rejection_is_one_error_event_and_never_throws(self):
        self.assertEqual(self.out["rejections"], ["Uncaught (in promise) " + said for said in
                         ("Error: x", "undefined", "[object Object]", "Symbol(s)", "[object]")] + ["Uncaught (in promise) " + "y" * 178])
        self.assertEqual(self.out["listening"], {"before": 0, "during": 1, "after": 0})

    def test_network_off_still_sends_the_recording_id(self):
        self.assertEqual(self.out["quiet"], {"kept": 0, "header": True})

    def test_menu_lists_the_four_types_and_the_limits(self):
        menu = self.out["menu"]
        for key in ("click", "network", "console", "verbose", "nav"):
            self.assertIn(f'data-rt="{key}"', menu)
        self.assertIn("Keeps 50 events. When full, the type over its share drops its oldest first: 15 clicks, 15 requests, 10 console lines, 10 page changes", menu)


class TestTrimTimeline(unittest.TestCase):
    def test_within_the_cap_is_unchanged(self):
        tl = [ev(i, "fetch") for i in range(50)]
        self.assertEqual(trim_timeline(tl, 50), tl)

    def test_over_the_cap_drops_the_noisy_type_first(self):
        tl = [ev(0, "click", "#a")] + [ev(i + 1, "fetch", str(i)) for i in range(60)]
        out = trim_timeline(tl, 50)
        self.assertEqual(len(out), 50)
        self.assertEqual(out[0]["target"], "#a")
        self.assertEqual(out[1]["target"], "11")

    def test_order_and_extra_fields_are_kept(self):
        tl = [ev(i, "console", level="warn") for i in range(40)] + [ev(40 + i, "click") for i in range(20)]
        out = trim_timeline(tl, 50)
        self.assertEqual([e["t"] for e in out], sorted(e["t"] for e in out))
        self.assertTrue(all(e.get("level") == "warn" for e in out if e["type"] == "console"))

    def test_other_types_give_way_before_a_click(self):
        tl = [ev(0, "click", "#a")] + [ev(1 + i, "input") for i in range(5)]
        tl += [ev(10 + i, k) for i, k in enumerate(["click"] * 14 + ["fetch"] * 15 + ["console"] * 10 + ["nav"] * 10)]
        out = trim_timeline(tl, 50)
        self.assertEqual((len(out), out[0]["target"]), (50, "#a"))
        self.assertEqual(sum(e["type"] == "input" for e in out), 0)

    def test_room_left_goes_to_the_newest_dropped(self):
        tl = [ev(i, "fetch", str(i)) for i in range(60)]
        out = trim_timeline(tl, 50)
        self.assertEqual([e["target"] for e in out], [str(i) for i in range(10, 60)])

    def test_a_huge_timeline_is_linear(self):
        import time
        started = time.monotonic()
        out = trim_timeline([{}] * 20000, 50)
        self.assertEqual(len(out), 50)
        self.assertLess(time.monotonic() - started, 1.0)

    def test_odd_input(self):
        self.assertEqual(trim_timeline(None), [])
        self.assertEqual(trim_timeline(["x"] * 3, 2), ["x", "x"])
        self.assertEqual(sum(TYPE_LIMITS.values()), 50)


class TestStoreKeepsPerTypeLimits(unittest.TestCase):
    def setUp(self):
        self.ws = Path(tempfile.mkdtemp(prefix="sysdiag_recopts_")).resolve()
        self.addCleanup(shutil.rmtree, self.ws, ignore_errors=True)

    def call(self, method, path, body=None):
        raw = json.dumps(body).encode() if body is not None else b""
        status, _, out = R.handle(method, path, "", JSON_H, "127.0.0.1", raw, self.ws, ENV_ON)
        return status, json.loads(out)

    def create(self, rec):
        status, created = self.call("POST", "/observation", rec)
        self.assertEqual(status, 201)
        return self.call("GET", f"/observations/{created['id']}")[1]

    def test_post_patch_and_add_trace_keep_the_click(self):
        noisy = [ev(0, "click", "#a")] + [ev(i + 1, "console", str(i), level="error") for i in range(70)]
        entry = self.create({"kind": "note", "message": "m", "recording_id": "rec-aaaaaa", "timeline": noisy})
        self.assertEqual(entry["timeline"][0]["target"], "#a")
        self.assertEqual(len(entry["timeline"]), 50)
        trace = {"recording_id": "rec-bbbbbb", "window": {"types": ["click", "console"]}, "timeline": noisy}
        status, entry = self.call("PATCH", f"/observations/{entry['id']}", {"add_trace": trace})
        self.assertEqual(status, 200)
        last = entry["traces"][-1]
        self.assertEqual((last["timeline"][0]["target"], last["window"]["types"]), ("#a", ["click", "console"]))
        status, entry = self.call("PATCH", f"/observations/{entry['id']}", {"timeline": noisy})
        self.assertEqual(entry["timeline"][0]["target"], "#a")

    def test_an_old_trace_loads_unchanged(self):
        old = [ev(i, "fetch", f"/app/{i}", status=200, ms=3) for i in range(50)]
        entry = self.create({"kind": "network", "message": "old", "recording_id": "rec-cccccc", "timeline": old})
        self.assertEqual(entry["timeline"], old)
        self.assertEqual(entry["traces"][0]["timeline"], old)


if __name__ == "__main__":
    unittest.main()
