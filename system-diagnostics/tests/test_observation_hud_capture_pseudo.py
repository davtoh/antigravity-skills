#!/usr/bin/env python3
"""Chrome-gated tests for OBS-045 and OBS-048: ::before and ::after are painted wherever their rule lives, an image that cannot
load inside the picture leaves a note, and the orange Pick highlight stays out of a full page. Skips without Chrome."""
import base64
import json
import unittest

from test_observation_hud_capture import _chrome_available, decode_gray
from test_observation_hud_capture_diff import BLOCK_IFRAME, LINKED, _fill
from test_observation_hud_capture_forms import WATCH_XML
from test_observation_hud_capture_xml import HudPageMixin

HUD = "window.__FRONTIER_HUD__"
PICKED = HUD + ".capture(document.getElementById('t'), {})"
FULL = HUD + ".capture(null, {full: true})"
MARK = "data-frontier-ps"
BOX = "content:'';display:block;width:80px;height:40px;background:rgb(0,0,0)"
TARGET = "<div id=t style='width:200px;height:60px;background:rgb(255,255,255)'></div>"
TOP = 100  # the fixture's black block ends here, so #t starts here in a full page


def _head_style(css):
    return f"document.head.appendChild(document.createElement('style')).textContent = {json.dumps(css)}; 0"


def _rows(shot):
    return decode_gray(base64.b64decode(shot["png"].split(",", 1)[1]))[2]


@unittest.skipUnless(_chrome_available(), "Chrome/Chromium not available")
class HudCapturePseudo(HudPageMixin, unittest.TestCase):
    def _assert_box(self, shot, top=0):
        """Tier 1 with the 80x40 black box painted at the start of the white target."""
        self.assertEqual((shot["tier"], shot["failures"]), (1, []))
        rows = _rows(shot)
        self.assertLess(rows[top + 20][40], 20, "pseudo-element not painted")
        self.assertGreater(rows[top + 20][120], 235, "pseudo-element too wide")
        self.assertGreater(rows[top + 50][40], 235, "pseudo-element too tall")

    def test_painted_wherever_the_rule_lives(self):
        for side in ("before", "after"):
            css = f"#t::{side}{{{BOX}}}"
            for where, setup in {"head style": (_fill(TARGET), _head_style(css)), "linked sheet": (_fill(LINKED % css.replace("#", "%23").replace("'", "%22") + TARGET),)}.items():
                with self.subTest(side=side, where=where):
                    picked, full = self._run(*setup, PICKED, FULL)[-2:]
                    self._assert_box(picked)
                    self._assert_box(full, TOP)

    def test_painted_when_the_browser_defaults_are_unknown(self):
        self._assert_box(self._run(_fill(TARGET), _head_style(f"#t::before{{{BOX}}}"), BLOCK_IFRAME, PICKED)[-1])

    def test_painted_on_a_tag_that_is_renamed_for_xml(self):
        markup = TARGET.replace("></div>", "><o:p id=n style='display:block'></o:p></div>")
        self._assert_box(self._run(_fill(markup), _head_style(f"#n::before{{{BOX}}}"), PICKED)[-1])

    def test_linked_sheet_overrides_a_style_element_rule(self):
        style = "<style>#t::before{%s;background:rgb(255,255,255)!important;width:200px}</style>" % BOX
        linked = LINKED % "div%23t::before{width:80px!important;background:rgb(0,0,0)!important}"
        self._assert_box(self._run(_fill(style.replace("!important", "") + linked + TARGET), PICKED)[-1])

    def test_nothing_is_added_without_a_painted_pseudo_element(self):
        cases = {
            "none at all": "",
            "content none": "<style>#t::before{%s;content:none}</style>" % BOX,
            "turned off by a linked sheet": "<style>#t::before{%s}</style>" % BOX + LINKED % "div%23t::before{content:none}",
            "display none": "<style>#t::before{%s;display:none}</style>" % BOX,
        }
        for name, head in cases.items():
            with self.subTest(name):
                shot, xml = self._run(_fill(head + TARGET), WATCH_XML, PICKED, "window.__xml")[-2:]
                self.assertEqual((shot["tier"], shot["failures"]), (1, []))
                self.assertNotIn(MARK, xml)
                self.assertGreater(min(min(row) for row in _rows(shot)), 235, "something was painted")
                full = self._run(_fill(head + TARGET), FULL)[-1]
                self.assertGreater(_rows(full)[TOP + 20][40], 235, "a rule carried in the clone painted it")

    def test_quotes_the_page_turned_off_stay_off(self):
        markup = "<style>q::before,q::after{content:none}</style><div id=t style='background:#fff;height:30px'><q></q></div>"
        shot = self._run(_fill(markup), PICKED)[-1]
        self.assertGreater(min(min(row) for row in _rows(shot)), 235, "the browser's own quotes came back")

    def test_image_that_cannot_load_keeps_the_shot_and_is_named_once(self):
        for prop in ("content:url(/xo.png)", "content:'';background-image:url(/xo.png)"):
            with self.subTest(prop):
                markup = "<style>#t::before,#t i::before{%s}</style>" % prop + TARGET.replace("></div>", "><i></i><i></i></div>")
                shot = self._run(_fill(markup), PICKED)[-1]
                self.assertEqual((shot["tier"], len(shot["failures"])), (1, 1), shot["failures"])
                self.assertRegex(shot["failures"][0], r"^pseudo-element image not captured: http\S+/xo\.png$")

    def test_embedded_image_leaves_no_note(self):
        svg = "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='80' height='40'%3E%3Crect width='80' height='40'/%3E%3C/svg%3E"
        css = '#t::before{content:"";display:block;width:80px;height:40px;background-image:url("%s")}' % svg
        self._assert_box(self._run(_fill(TARGET), _head_style(css), PICKED)[-1])

    def test_page_is_not_changed(self):
        before, _, after = self._run(_head_style(f"#bad::before{{{BOX}}}") + "; document.documentElement.outerHTML", FULL + ".then(() => 0)",
                                     "document.documentElement.outerHTML")
        self.assertEqual(before, after)

    def test_full_page_leaves_out_the_pick_highlight_and_pick_stays_on(self):
        hover = HUD + ".pick(); t.dispatchEvent(new MouseEvent('mousemove', {bubbles: true, composed: true})); !!document.getElementById('__frontier_hud_box__')"
        plain, shown, during, state = self._run(_fill(TARGET), FULL, hover, FULL,
                                                f"[{HUD}.isPicking(), document.getElementById('__frontier_hud_box__').style.display]")[1:]
        self.assertTrue(shown)
        self.assertEqual((during["tier"], during["failures"]), (1, []))
        self.assertTrue(plain["png"] == during["png"], "the highlight is in the picture")
        self.assertEqual(state, [True, "block"])


if __name__ == "__main__":
    unittest.main()
