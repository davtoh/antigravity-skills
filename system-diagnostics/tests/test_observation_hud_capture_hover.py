#!/usr/bin/env python3
"""Chrome-gated OBS-042 check: a pick that only shows while hovered can still be shot, and a pick that is gone is reported.
Also a pick inside a same-origin frame. Runs the real bundle; skips without Chrome."""
import json
import unittest

from test_observation_hud_capture import _chrome_available
from test_observation_hud_capture_xml import HudPageMixin

# A video card as large sites build it: the overlay covers the picture, and only the hovered state has the class.
CARD = """bad.innerHTML = '<div id=card style="position:relative;width:200px;height:100px;background:#333">' +
  '<div class="overlayBox overlayHoverVisible" style="position:absolute;inset:0"><i class="shade" style="display:block;height:100px"></i></div></div>' +
  '<div class="overlayBox"></div>'; window.box = bad.querySelector('.overlayBox'); window.H = window.__FRONTIER_HUD__;
  H.clearPicks(); 0"""  # clearPicks: the draft of the test before is restored from localStorage
PICK = "H.pick(); bad.querySelector('.shade').click(); H.lastPick.selector"
SHOOT = """H.captureShots({ page_path: H.pagePath(), elements: H.activePicks() }, false).then(c => ({ message: c.message || '', note: H.skipNote(c),
  shots: c.results.map(r => ({ tier: r.tier, tag: r.tag, w: r.rect.w, h: r.rect.h, selector: r.selector, failures: r.failures })) }))"""
HIDDEN = "picked element is hidden now: shot its container"


@unittest.skipUnless(_chrome_available(), "Chrome/Chromium not available")
class HudCaptureHoverPicks(HudPageMixin, unittest.TestCase):
    def shoot_after(self, leave):
        _, selector, _, out = self._run(CARD, PICK, f"box.classList.remove('overlayHoverVisible'); {leave}; 0", SHOOT)
        return selector, out

    def test_selector_leaves_out_classes_that_come_and_go(self):
        selector, out = self.shoot_after("0")
        self.assertNotIn("Hover", selector)
        self.assertEqual((len(out["shots"]), out["note"]), (1, ""))
        self.assertEqual(out["shots"][0]["failures"], [])

    def test_hidden_or_removed_overlay_is_shot_as_the_card_behind_it(self):
        for name, leave in (("transparent", "box.style.opacity = 0"), ("not rendered", "box.style.display = 'none'"), ("removed", "box.remove()")):
            with self.subTest(name):
                selector, out = self.shoot_after(leave)
                self.assertEqual(len(out["shots"]), 1, out)
                shot = out["shots"][0]
                self.assertEqual((shot["tier"], shot["w"], shot["h"], shot["selector"]), (1, 200, 100, selector))
                self.assertIn(HIDDEN, shot["failures"])
                self.assertEqual(out["note"], "; 1 hidden now, shot its container")

    def test_a_closed_dialog_is_not_shot_as_the_whole_page(self):
        out = self._run(CARD, PICK, "document.getElementById('card').remove(); 0", SHOOT)[3]
        self.assertEqual(out["shots"], [])
        self.assertIn("may only show while hovered or open", out["message"])

    def test_missing_pick_is_counted_next_to_the_shots(self):
        out = self._run(CARD, PICK, "document.getElementById('card').remove(); H.addPick({ selector: '#block', rect: null }); 0", SHOOT)[3]
        self.assertEqual((len(out["shots"]), out["note"]), (1, "; 1 not on the page now"))

    def test_remembered_element_is_not_used_after_the_page_changed(self):
        gone = "history.pushState({}, '', '?next=1'); box.remove(); 0"
        self.assertEqual(self._run(CARD, PICK, gone, SHOOT)[3]["shots"], [])

    def test_pick_inside_a_frame_is_shot(self):
        frame = "bad.innerHTML = '<iframe id=f srcdoc=\"<button id=inner style=width:80px;height:30px>In</button>\"></iframe>'; new Promise(r => setTimeout(r, 400))"
        pick = "window.H = window.__FRONTIER_HUD__; H.clearPicks(); H.pick(); document.getElementById('f').contentDocument.getElementById('inner').click(); H.lastPick.selector"
        _, selector, out = self._run(frame, pick, SHOOT)
        self.assertEqual(selector, "#f >>> #inner")
        self.assertEqual([(s["tier"], s["w"], s["h"]) for s in out["shots"]], [(1, 80, 30)], json.dumps(out))


if __name__ == "__main__":
    unittest.main()
