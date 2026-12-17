#!/usr/bin/env python3
"""Chrome-gated tests: a scroll box keeps its real width and height in the capture, whatever its box-sizing or scrollbar axis.
Scrollbars are forced to take space (as on Linux and Windows); macOS overlays them, which hid this. Skips without Chrome."""
import json
import unittest

from test_observation_hud_capture import _chrome_available
from test_observation_hud_capture_forms import WATCH_XML
from test_observation_hud_capture_xml import HudPageMixin

HUD = "window.__FRONTIER_HUD__"
BARS = "<style>#box::-webkit-scrollbar{width:15px;height:15px}</style>"
INNER = "<div style='width:300px;height:300px'></div>"
OVERFLOWS = ["overflow:scroll", "overflow-y:scroll;overflow-x:hidden", "overflow-x:scroll;overflow-y:hidden", "overflow:auto"]
# Border box of the #box clone, read from the captured markup: inline width/height plus border (2px a side) for content-box.
CLONE_SIZE = """(() => { const b = new DOMParser().parseFromString(window.__xml, 'text/xml').getElementById('box'), s = b.style,
  add = s.getPropertyValue('box-sizing') === 'border-box' ? 0 : 4;
  return [parseFloat(s.getPropertyValue('width')) + add, parseFloat(s.getPropertyValue('height')) + add]; })()"""


@unittest.skipUnless(_chrome_available(), "Chrome/Chromium not available")
class HudCaptureScrollBoxes(HudPageMixin, unittest.TestCase):
    def test_scroll_box_keeps_its_size_in_the_clone(self):
        for overflow in OVERFLOWS:
            for sizing in ("content-box", "border-box"):
                with self.subTest(overflow=overflow, sizing=sizing):
                    html = f"{BARS}<div id=box style='width:60px;height:60px;border:2px solid red;{overflow};box-sizing:{sizing}'>{INNER}</div>"
                    live, _, clone = self._run(
                        f"bad.innerHTML = {json.dumps(html)}; (r => [r.width, r.height])(document.getElementById('box').getBoundingClientRect())",
                        WATCH_XML + f"; {HUD}.capture(bad, {{}}).then(() => 0)", CLONE_SIZE)
                    self.assertEqual(clone, live)


if __name__ == "__main__":
    unittest.main()
