#!/usr/bin/env python3
"""Chrome-gated tests for OBS-015 A: a capture reports its steps in order, lets the tab breathe, keeps the HUD visible but out
of the picture, and asks for a second click before a full page on a large document. Skips without Chrome."""
import base64
import unittest

from test_observation_hud_capture import _chrome_available, decode_gray
from test_observation_hud_capture_xml import HudPageMixin

HUD = "window.__FRONTIER_HUD__"
FILL = "bad.innerHTML = '<p><b>x</b><i>y</i></p>'.repeat(%d); 0"
# Uploads answer 201 without a server; __xml keeps what was serialized.
STUB = f"""(() => {{ {HUD}.rawFetch = () => Promise.resolve({{ status: 201, json: () => Promise.resolve({{ n: 1 }}) }});
  const R = window.XMLSerializer; window.XMLSerializer = function () {{ return {{ serializeToString(n) {{
    return window.__xml = new R().serializeToString(n); }} }}; }}; }})(); 0"""
STEPS = f"""(async () => {{ const steps = []; let ticks = 0; const timer = setInterval(() => ticks++, 1);
  const shot = await {HUD}.capture(null, {{ full: true, onStep: (name, pct, pass) => steps.push([name, pct, pass, ticks]) }});
  clearInterval(timer); return {{ steps, tier: shot.tier, failures: shot.failures }}; }})()"""
# Runs a drawer capture and returns every status text; `during` runs at the first inlining text.
ACTION = f"""new Promise(done => {{ const said = []; let ran = false;
  {HUD}.captureAction({{ id: 'OBS-001' }}, true, (text, good) => {{ said.push(text);
    if (/^Inlining/.test(text) && !ran) {{ ran = true; %s }}
    if (good !== undefined || /^Large/.test(text)) done(said); }}); }})"""
STATUS = f"{HUD}.panelEl.querySelector('[data-a=status]').textContent"


def _names(texts):
    """Texts without repeats, with the percentage removed."""
    out = []
    for text in texts:
        name = "Inlining styles" if text.startswith("Inlining styles") else text
        if not out or out[-1] != name:
            out.append(name)
    return out


@unittest.skipUnless(_chrome_available(), "Chrome/Chromium not available")
class HudCaptureSteps(HudPageMixin, unittest.TestCase):
    def test_steps_arrive_in_order_and_timers_run_between_slices(self):
        res = self._run(FILL % 1000, STEPS)[1]
        self.assertEqual((res["tier"], res["failures"]), (1, []))
        self.assertEqual(_names([s[0] for s in res["steps"]]), ["clone", "inline", "serialize", "paint"])
        inline = [s for s in res["steps"] if s[0] == "inline"]
        pcts = [s[1] for s in inline]
        self.assertEqual((pcts[0], pcts[-1], pcts), (0, 100, sorted(pcts)))
        self.assertGreater(len(pcts), 3, "3000 nodes must take several slices")
        self.assertGreater(inline[-1][3], inline[0][3], "no timer ran while styles were inlined: the tab was blocked")

    def test_drawer_says_each_step_and_the_hud_stays_visible_but_is_not_captured(self):
        said, seen, xml = self._run(STUB, ACTION % f"window.__seen = getComputedStyle({HUD}.panelEl).visibility;", "window.__seen", "window.__xml")[1:]
        self.assertEqual(_names(said), ["Capturing...", "Cloning the page...", "Inlining styles", "Painting...", "Uploading...",
                                        "Captured 1 for OBS-001 (tier 1)"])
        self.assertEqual(seen, "visible")
        self.assertIn('id="block"', xml)
        self.assertNotIn("__frontier_hud__", xml)

    def test_page_changing_mid_capture_does_not_shift_styles(self):
        """Removing an early sibling after the clone must not pair later elements with the wrong clone."""
        shot = self._run(
            FILL % 700,
            "document.body.insertAdjacentHTML('afterbegin', '<div id=gone></div>'); 0",
            f"""{HUD}.capture(null, {{ full: true, onStep: (name, pct) => {{
              const gone = document.getElementById('gone'); if (name === 'inline' && gone) gone.remove(); }} }})""")[2]
        self.assertEqual((shot["tier"], shot["failures"]), (1, []))
        _, _, rows = decode_gray(base64.b64decode(shot["png"].split(",", 1)[1]))
        self.assertLess(rows[50][50], 20, "block not painted")

    def test_second_click_while_running_is_refused_and_the_next_one_works(self):
        first, second, third = self._run(
            STUB, ACTION % f"{HUD}.captureObservation({{ id: 'OBS-002' }}, true).then(r => window.__second = r);",
            "window.__second", f"{HUD}.captureObservation({{ id: 'OBS-002' }}, true)")[1:]
        self.assertEqual(first[-1], "Captured 1 for OBS-001 (tier 1)")
        self.assertRegex(second["message"], "^Another capture is still running")
        self.assertEqual(third["http"], 201)

    def test_large_page_warns_first_and_captures_on_the_second_click(self):
        go = ACTION % ""
        dialog = f"{HUD}.dialogCapture(true)"
        warn, done, again, other = self._run(STUB + f"; {HUD}.BIG_PAGE = 5; 0", go, go, go, dialog)[1:]
        self.assertEqual(len(warn), 1)
        self.assertRegex(warn[0], r"^Large page: \d+ nodes, about \d+ s\. Choose Full page again")
        self.assertEqual(done[-1], "Captured 1 for OBS-001 (tier 1)")
        self.assertEqual((len(again), again[0][:10]), (1, "Large page"))
        self.assertRegex(other, "^Large page", "a warning on a card must not arm the dialog")

    def test_default_threshold_counts_the_page_without_the_hud(self):
        small, big = self._run(FILL % 3000, f"{HUD}.bigPageWarning('k')", FILL % 3400, f"{HUD}.bigPageWarning('k')")[1::2]
        self.assertEqual(small, "")
        self.assertRegex(big, r"^Large page: 10,2\d\d nodes, about 7 s\.")

    def test_late_progress_does_not_overwrite_the_dialog_status(self):
        status = self._run(STUB, f"""(async () => {{ const late = {HUD}.dialogCapture(true); {HUD}.cancelEdit();
          const before = {STATUS}, seen = [], timer = setInterval(() => seen.push({STATUS}), 1);
          await late; clearInterval(timer); return {{ before, seen: [...new Set(seen)], after: {STATUS} }}; }})()""")[1]
        self.assertEqual(status["before"], "Edit cancelled")
        self.assertFalse([s for s in status["seen"] if s.startswith(("Cloning", "Inlining", "Painting"))], status)
        self.assertRegex(status["after"], "^Discarded capture")


if __name__ == "__main__":
    unittest.main()
