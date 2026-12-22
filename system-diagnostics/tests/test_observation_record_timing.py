#!/usr/bin/env python3
"""OBS-034: click timing in a recording. Node VM (skips without `node`), store list summary, and real clicks in Chrome (skips without it)."""

import asyncio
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
from observation_routes import _list_row  # noqa: E402
from observation_store import sanitize_record  # noqa: E402
from observation_traces import MAX_SLOW, slow_actions, trace_summary  # noqa: E402
from test_observation_hud_capture import _chrome_available  # noqa: E402
from test_observation_hud_capture_xml import HudPageMixin  # noqa: E402

DRIVER = ROOT / "tests" / "fixtures" / "hud" / "record_timing_driver.js"
HUD = "window.__FRONTIER_HUD__"


def click(target, **perf):
    return {"t": 1, "type": "click", "target": target, **({"perf": perf} if perf else {})}


class DriverMixin:
    """Runs the Node driver once per class."""

    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as td:
            bundle = Path(td).resolve() / "bundle.js"
            bundle.write_text(observation_assets.hud_bundle(), encoding="utf-8")
            proc = subprocess.run(["node", str(DRIVER), str(bundle)], capture_output=True, text=True, encoding="utf-8", timeout=60)
        assert proc.returncode == 0, proc.stderr
        cls.out = json.loads(proc.stdout)


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestHudClickTiming(DriverMixin, unittest.TestCase):
    def test_a_slow_handler_names_script_request_and_next_paint(self):
        self.assertEqual(self.out["perf"][0], {
            "step": "script", "ms": 300, "name": "slowSave", "link": "during", "inp_ms": 304, "render_ms": 20,
            "script": {"name": "slowSave", "invoker": "BUTTON#save.onclick", "source": "/js/app.js", "ms": 300, "forced_layout_ms": 40, "link": "during"},
            "request": {"target": "/app/save?token", "ms": 200, "link": "during"}})

    def test_a_fast_click_with_a_slow_request_is_read_at_stop(self):
        self.assertEqual(self.out["perf"][1], {"step": "request", "ms": 1500, "name": "/app/load", "link": "during", "request": {"target": "/app/load", "ms": 1500, "link": "during"}})
        self.assertEqual(self.out["midway"], "/app/load")

    def test_a_poll_after_a_slow_click_is_not_its_slowest_step(self):
        perf = self.out["perf"][2]
        self.assertEqual((perf["step"], perf["ms"], perf["request"]["link"]), ("script", 100, "after"))

    def test_no_query_value_or_data_url_content_is_kept(self):
        self.assertEqual(self.out["perf"][2]["script"]["invoker"], "IMG[src=/a.png].onload")
        self.assertEqual(self.out["perf"][2]["script"]["source"], "data")
        text = json.dumps(self.out)
        for leak in ("abc", "secret", "cdn.example.test"):
            self.assertNotIn(leak, text)

    def test_rendering_and_the_next_click_stay_apart(self):
        grid, after = self.out["perf"][3:5]
        self.assertEqual((grid["step"], grid["ms"], "request" in grid), ("render", 330, False))
        self.assertEqual((after["step"], after["name"]), ("request", "/app/next"))

    def test_nothing_measured_or_too_late_adds_nothing(self):
        self.assertEqual(self.out["perf"][5:], [None, None])

    def test_chip_shows_the_slowest_and_lists_each_click(self):
        self.assertEqual(self.out["label"], " slowest: request 1500 ms")
        self.assertEqual(self.out["title"].count("\n"), 5)
        self.assertIn("\n#save: script slowSave 300 ms", self.out["title"])
        self.assertIn("(7) slowest: request 1500 ms</span>", self.out["chip"])
        self.assertNotIn("<b>", self.out["serverLabel"])
        self.assertEqual(self.out["noLabel"], "")

    def test_observers_run_only_when_asked_and_stop_with_the_recording(self):
        self.assertEqual(self.out["timing"], ["event", "long-animation-frame", "resource"])
        self.assertEqual((self.out["stopped"], self.out["offObservers"], self.out["noClicksObservers"]), (0, 0, 0))
        self.assertFalse(self.out["offWindow"])
        self.assertIn('data-rt="perf"', self.out["menu"])

    def test_a_browser_without_the_entry_types_still_records(self):
        self.assertEqual((self.out["partial"], self.out["unsupported"]), (["resource"], [None]))


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestHudClickTimingEdges(DriverMixin, unittest.TestCase):
    def test_quoted_relative_and_data_src_lose_their_query(self):
        self.assertEqual(self.out["invokers"], ["IMG[src=/pic.png].onerror", "IMG[src=data].onload", "IMG[src=/x.png]", "/js/app.js", "DIV#root.onclick"])

    def test_later_longer_work_does_not_hide_a_slow_click(self):
        script, render = self.out["review"][:2]
        self.assertEqual((script["name"], script["ms"], script["script"]["link"]), ("slowSave", 100, "during"))
        self.assertEqual((render["step"], render["ms"], render["link"]), ("render", 330, "during"))

    def test_polling_for_minutes_does_not_drop_an_early_click(self):
        self.assertEqual((self.out["review"][2]["name"], self.out["review"][2]["ms"]), ("/app/first", 1500))

    def test_an_unknown_source_stays_empty(self):
        self.assertEqual(self.out["review"][3]["script"]["source"], "")


class TestTraceSummary(unittest.TestCase):
    def test_list_row_has_slow_only_for_timed_clicks(self):
        timed = {"recording_id": "rec-a", "window": None, "timeline": [click("#a", step="script", ms=300, name="f"), click("#b")]}
        plain = {"recording_id": "rec-b", "window": None, "timeline": [click("#b")]}
        rows = _list_row({"traces": [timed, plain]})["traces"]
        self.assertEqual(rows[0]["slow"], [{"target": "#a", "step": "script", "name": "f", "ms": 300}])
        self.assertEqual(rows[1], {"recording_id": "rec-b", "window": None, "count": 1})

    def test_odd_input_and_the_cap(self):
        odd = [None, "x", {"type": "click", "perf": "x"}, click("#a", ms="1"), {"type": "fetch", "perf": {"ms": 1}}]
        self.assertEqual(slow_actions(odd), [])
        self.assertEqual(slow_actions(None), [])
        self.assertEqual(trace_summary({})["count"], 0)
        many = slow_actions([click(str(i), step="script", ms=i, name="f") for i in range(40)])
        self.assertEqual((len(many), many[-1]["target"]), (MAX_SLOW, "39"))

    def test_the_store_keeps_perf(self):
        event = click("#a", step="request", ms=9, name="/app/x", request={"target": "/app/x", "ms": 9, "link": "during"})
        rec = sanitize_record({"kind": "note", "message": "m", "recording_id": "rec-a", "timeline": [event]})
        self.assertEqual(rec["timeline"][0], event)


# The handler goes in a real <script>: Chrome names no function for code injected through the debugger.
APP = """function slowGo() { const t = performance.now(); while (performance.now() - t < 150) { /* busy */ } fetch('/fixture.html?key=abc'); }
document.getElementById('go').addEventListener('click', slowGo);"""
PAGE = f"""(() => {{ document.body.innerHTML = '<button id=go style="position:fixed;left:0;top:0;width:80px;height:40px">go</button>';
  const app = document.createElement('script'); app.textContent = {json.dumps(APP)}; document.body.appendChild(app);
  {HUD}.setRecOption('perf', true); {HUD}.record(); }})(); 0"""


@unittest.skipUnless(_chrome_available(), "Chrome/Chromium not available")
class TestClickTimingInChrome(HudPageMixin, unittest.TestCase):
    async def _run_async(self, cdp, scripts):
        await super()._run_async(cdp, [PAGE])
        await cdp.send("Page.bringToFront")
        for kind in ("mousePressed", "mouseReleased"):
            await cdp.send("Input.dispatchMouseEvent", {"type": kind, "x": 20, "y": 20, "button": "left", "clickCount": 1})
        await asyncio.sleep(0.6)
        res = await cdp.send("Runtime.evaluate", {"expression": scripts[0], "returnByValue": True})
        return res["result"].get("value")

    def test_a_real_click_names_its_handler_and_request(self):
        perf = self._run(f"{HUD}.stop(); {HUD}.finished.timeline.find(e => e.type === 'click').perf")
        self.assertEqual((perf["script"]["name"], perf["script"]["link"]), ("slowGo", "during"))
        self.assertGreaterEqual(perf["script"]["ms"], 145)
        self.assertEqual((perf["request"]["target"], perf["request"]["link"]), ("/fixture.html?key", "during"))
        # A busy CI runner's loopback fetch can exceed the 150 ms busy loop, so top may name either step.
        steps = {("script", "slowGo"): perf["script"]["ms"], ("request", "/fixture.html?key"): perf["request"]["ms"]}
        if "render_ms" in perf:
            steps[("render", "rendering")] = perf["render_ms"]
        self.assertEqual(perf["link"], "during")
        self.assertIn((perf["step"], perf["name"]), steps)
        self.assertEqual(perf["ms"], steps[(perf["step"], perf["name"])])
        self.assertGreaterEqual(perf["ms"], max(perf["script"]["ms"], perf["request"]["ms"]))


if __name__ == "__main__":
    unittest.main()
