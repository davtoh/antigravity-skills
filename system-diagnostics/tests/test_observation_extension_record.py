"""Record in the extension: the main-world tap reports the page's own activity and puts the page back on Stop."""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _extension_page as fixture  # noqa: E402
from _cdp_pipe import wait_for  # noqa: E402
from _extension_page import PageHandler  # noqa: E402

FETCHES = "return H.timeline.filter(e => e.type === 'fetch').length;"


class ExtensionRecordTests(fixture.ExtensionCase):
    def click(self, page, selector):
        x, y = self.browser.js(page, f"(() => {{ const r = document.querySelector({json.dumps(selector)}).getBoundingClientRect();"
                                     " return [r.x + r.width / 2, r.y + r.height / 2]; })()")
        for kind in ("mousePressed", "mouseReleased"):
            self.browser.send("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left", "clickCount": 1}, page)

    def native_fetch(self, page):
        return self.browser.js(page, "/native code/.test(fetch.toString()) && /native code/.test(console.error.toString())")

    def test_record_sees_the_page_and_puts_it_back(self):
        page, _ = self.open_with_hud()
        self.assertTrue(self.native_fetch(page))
        rid = self.hud(page, "return H.record();")
        wait_for(lambda: not self.native_fetch(page))
        self.click(page, "#target")
        self.browser.js(page, "location.hash = 'hashed'")
        wait_for(lambda: self.hud(page, FETCHES) == 2)
        timeline = self.hud(page, "H.stop(); return H.finished.timeline;")
        got = sorted((e["type"], e["target"], e.get("method") or "", e.get("status")) for e in timeline if e["type"] != "nav")
        self.assertEqual(got, [("click", "#target", "", None), ("console", "page-err", "", None), ("error", "Uncaught Error: boom", "", None),
                               ("fetch", "/ping?secret", "GET", 200), ("fetch", "/xhr", "POST", 200)])
        navs = [e["target"] for e in timeline if e["type"] == "nav"]
        self.assertEqual(navs.count("/strict#pushed"), 1, navs)
        self.assertIn("/strict#hashed", navs)
        self.assertEqual(sorted(PageHandler.calls), [("/ping", rid), ("/xhr", rid)])
        self.assertTrue(self.native_fetch(page), "the page's own functions are back after Stop")
        PageHandler.calls.clear()
        self.browser.js(page, "fetch('/ping').then(() => 1)")
        self.assertEqual(PageHandler.calls, [("/ping", None)])

    def test_record_twice_and_options_reach_the_tap(self):
        page, _ = self.open_with_hud()
        self.hud(page, "H.setRecOption('verbose', true); H.setRecOption('perf', true); H.record();")
        wait_for(lambda: not self.native_fetch(page))
        self.hud(page, "H.stop(); H.record();")
        wait_for(lambda: not self.native_fetch(page))
        self.click(page, "#target")
        wait_for(lambda: self.hud(page, FETCHES) == 2)
        timeline = self.hud(page, "await new Promise(r => setTimeout(r, 300)); H.stop(); return H.finished.timeline;")
        self.assertEqual([e["target"] for e in timeline if e.get("level") == "warn"], ["page-warn"])
        self.assertEqual(len([e for e in timeline if e["type"] == "fetch"]), 2, "a second Record must not report twice")
        timing = next(e for e in timeline if e["type"] == "click")["perf"]
        self.assertEqual(timing["step"], "script")
        self.assertGreaterEqual(timing["ms"], 100)

    def test_the_tap_works_in_part_two_and_a_full_recording_puts_the_page_back(self):
        page, _ = self.open_with_hud()
        PageHandler.calls.clear()
        rid = self.hud(page, "return H.record();")
        wait_for(lambda: not self.native_fetch(page))
        fill = "for (let i = 0; i < {}; i++) H.log('click', '#fill');"
        self.hud(page, fill.format(50))
        self.click(page, "#target")
        wait_for(lambda: self.hud(page, FETCHES) == 2)
        self.assertEqual(self.hud(page, "return H.recordedParts().map(p => p.id);"), [rid, f"{rid}-p2"])
        self.assertEqual(sorted(PageHandler.calls), [("/ping", rid), ("/xhr", rid)])
        self.hud(page, fill.format(250))
        self.assertEqual(self.hud(page, "return [H.isRecording(), H.pendingTraces.map(p => p.timeline.length), H.finished.window.full];"), [False, [50] * 5, True])
        wait_for(lambda: self.native_fetch(page))

    def test_unhandled_rejection_is_one_error_event(self):
        page, _ = self.open_with_hud()
        self.hud(page, "H.record();")
        wait_for(lambda: not self.native_fetch(page))
        errors = "return H.timeline.filter(e => e.type === 'error').map(e => e.target);"
        reject = "Promise.reject({}); new Promise(r => setTimeout(r, 200))"
        self.browser.js(page, reject.format("new Error('x')"))
        self.browser.js(page, reject.format("undefined"))
        self.browser.js(page, "Promise.reject(new Error('handled')).catch(() => 0)")
        expected = ["Uncaught (in promise) Error: x", "Uncaught (in promise) undefined"]
        wait_for(lambda: len(self.hud(page, errors)) >= 2)
        self.assertEqual(self.hud(page, errors), expected)
        self.hud(page, "H.stop();")
        self.browser.js(page, reject.format("new Error('late')"))
        self.assertEqual(self.hud(page, errors), expected)

    def test_stop_before_the_tap_loads_leaves_the_page_alone(self):
        page, _ = self.open_with_hud()
        self.hud(page, "H.record(); H.stop(); await new Promise(r => setTimeout(r, 500));")
        self.assertTrue(self.native_fetch(page))

    def test_forged_tap_events_cannot_add_unknown_fields(self):
        page, _ = self.open_with_hud()
        self.hud(page, "H.record();")
        forged = [{"type": "click", "target": "fake"}, {"type": "constructor", "target": "x"},
                  {"type": "fetch", "target": "/f", "extra": {"status": "200", "ms": 5, "password": "p"}}]
        for event in forged:
            self.browser.js(page, f"document.dispatchEvent(new CustomEvent('__fhud_tap', {{detail: {json.dumps(json.dumps(event))}}}))")
        timeline = self.hud(page, "H.stop(); return H.finished.timeline;")
        self.assertEqual([{k: v for k, v in e.items() if k != "t"} for e in timeline], [{"type": "fetch", "target": "/f", "ms": 5}])


if __name__ == "__main__":
    unittest.main()
