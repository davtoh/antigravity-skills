#!/usr/bin/env python3
"""Chrome-gated tests for OBS-169: compositing overlapping sibling/positioned overlays on picked-element captures.

Covers the Scenario Combinations Matrix in `.TODO/hud_picked_element_overlay_compositing.md`. Standard library only.
"""
import base64
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
import observation_assets  # noqa: E402
from _cdp_page import stop_servers  # noqa: E402
from test_observation_hud_capture import _chrome_available, _serve, _solid_png, decode_gray  # noqa: E402
from test_observation_hud_capture_xml import HudPageMixin  # noqa: E402

DARK_PNG_URI = "data:image/png;base64," + base64.b64encode(_solid_png(200, 150, (20, 20, 20))).decode("ascii")
WAIT_IMG = "new Promise(r => { const i = document.getElementById('live-stream-img'); if (i.complete) r(); else i.onload = i.onerror = r; })"
WRAP_SERIALIZE = (
    "window.__serCalls = 0; const _XS = window.XMLSerializer; "
    "window.XMLSerializer = function () { return { serializeToString(n) { window.__serCalls++; return new _XS().serializeToString(n); } }; }; 0"
)
PAINT_CANVAS = (
    "const c = document.getElementById('bev-minimap'); const x = c.getContext('2d'); "
    "x.fillStyle = '#ffffff'; x.fillRect(0, 0, c.width, c.height); 0"
)


def _rows(shot):
    return decode_gray(base64.b64decode(shot["png"].split(",", 1)[1]))


def _set_body(html):
    return f"document.body.style.margin='0'; document.body.innerHTML={json.dumps(html)}; 0"


class BundleOverlayTests(unittest.TestCase):
    def test_overlay_module_is_es5_and_before_capture(self):
        files = observation_assets.HUD_FILES
        self.assertIn("hud_capture_overlays.js", files)
        self.assertLess(files.index("hud_capture_overlays.js"), files.index("hud_capture.js"))
        src = (ROOT / "assets" / "hud_capture_overlays.js").read_text(encoding="utf-8")
        for token in ("async ", "await ", "=>", "const ", "let "):
            self.assertNotIn(token, src)
        self.assertLessEqual(len(src.splitlines()), 300)


@unittest.skipUnless(_chrome_available(), "Chrome/Chromium not available")
class HudCaptureOverlaysTests(HudPageMixin, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.xo_srv = _serve(False)

    @classmethod
    def tearDownClass(cls):
        stop_servers(cls.xo_srv)
        super().tearDownClass()

    def test_media_without_overlays_keeps_fast_cap_media_path(self):
        html = (
            f'<div id="wrap" style="position:relative;width:400px;height:300px">'
            f'<img id="live-stream-img" src="{DARK_PNG_URI}" style="position:absolute;left:50px;top:40px;width:200px;height:150px">'
            f'<canvas id="bev-minimap" width="60" height="60" style="position:absolute;left:300px;top:200px"></canvas>'
            f'</div>'
        )
        shot = self._run(
            _set_body(html), PAINT_CANVAS, WAIT_IMG, WRAP_SERIALIZE,
            "window.__FRONTIER_HUD__.capture(document.getElementById('live-stream-img'), {}).then(r => ({tier:r.tier,size:r.size,failures:r.failures,calls:window.__serCalls,png:r.png}))",
        )[4]
        self.assertEqual((shot["tier"], shot["failures"], shot["size"], shot["calls"]), (1, [], {"w": 200, "h": 150}, 0))
        w, h, rows = _rows(shot)
        self.assertEqual((w, h), (200, 150))
        self.assertLess(rows[10][10], 40)
        self.assertLess(rows[140][190], 40)

    def test_picked_img_composites_overlapping_sibling_canvas(self):
        html = (
            f'<div id="wrap" style="position:relative;width:400px;height:300px;background:#00ff00">'
            f'<img id="live-stream-img" src="{DARK_PNG_URI}" style="position:absolute;left:50px;top:40px;width:200px;height:150px">'
            f'<canvas id="bev-minimap" width="60" height="60" style="position:absolute;left:190px;top:130px;width:60px;height:60px"></canvas>'
            f'</div>'
        )
        shot = self._run(
            _set_body(html), PAINT_CANVAS, WAIT_IMG,
            "window.__FRONTIER_HUD__.capture(document.getElementById('live-stream-img'), {})",
        )[3]
        self.assertEqual((shot["tier"], shot["failures"]), (1, []))
        self.assertEqual(shot["rect"], {"x": 50, "y": 40, "w": 200, "h": 150})
        w, h, rows = _rows(shot)
        self.assertEqual((w, h), (200, 150))
        self.assertLess(rows[20][20], 40, "uncovered img area must stay dark")
        self.assertGreater(rows[120][170], 220, "overlapping sibling canvas must be composited")

    def test_picked_img_composites_nested_positioned_overlay(self):
        html = (
            f'<div id="stage" style="position:relative;width:400px;height:300px">'
            f'<div class="media-wrap"><img id="live-stream-img" src="{DARK_PNG_URI}" style="display:block;width:200px;height:150px"></div>'
            f'<div class="hud-layer" style="position:absolute;left:0;top:0;width:400px;height:300px;pointer-events:none">'
            f'<div class="badge" style="position:absolute;left:10px;top:10px;width:40px;height:30px;background:#ffffff"></div>'
            f'</div></div>'
        )
        shot = self._run(
            _set_body(html), WAIT_IMG,
            "window.__FRONTIER_HUD__.capture(document.getElementById('live-stream-img'), {})",
        )[2]
        self.assertEqual((shot["tier"], shot["failures"]), (1, []))
        w, h, rows = _rows(shot)
        self.assertEqual((w, h), (200, 150))
        self.assertGreater(rows[25][25], 220, "nested overlay badge must be composited")
        self.assertLess(rows[120][150], 40, "uncovered img area must stay dark")

    def test_picked_img_composites_z_index_overlay_earlier_in_dom(self):
        html = (
            f'<div id="wrap" style="position:relative;width:300px;height:200px">'
            f'<canvas id="bev-minimap" width="50" height="50" style="position:absolute;left:20px;top:20px;z-index:5"></canvas>'
            f'<img id="live-stream-img" src="{DARK_PNG_URI}" style="position:relative;z-index:1;display:block;width:200px;height:150px">'
            f'</div>'
        )
        shot = self._run(
            _set_body(html), PAINT_CANVAS, WAIT_IMG,
            "window.__FRONTIER_HUD__.capture(document.getElementById('live-stream-img'), {})",
        )[3]
        self.assertEqual((shot["tier"], shot["failures"]), (1, []))
        w, h, rows = _rows(shot)
        self.assertEqual((w, h), (200, 150))
        self.assertGreater(rows[45][45], 220, "higher z-index sibling earlier in DOM must be composited")
        self.assertLess(rows[120][150], 40)

    def test_picked_img_composites_fixed_overlay_while_scrolled(self):
        html = (
            f'<div style="height:120px"></div>'
            f'<div style="position:relative;width:200px;height:150px">'
            f'<img id="live-stream-img" src="{DARK_PNG_URI}" style="display:block;width:200px;height:150px">'
            f'</div>'
            f'<div style="height:400px"></div>'
            f'<canvas id="bev-minimap" width="50" height="50" style="position:fixed;left:150px;top:100px;width:50px;height:50px"></canvas>'
        )
        shot = self._run(
            _set_body(html), PAINT_CANVAS, WAIT_IMG, "window.scrollTo(0, 120); 0",
            "window.__FRONTIER_HUD__.capture(document.getElementById('live-stream-img'), {})",
        )[4]
        self.assertEqual((shot["tier"], shot["failures"]), (1, []))
        w, h, rows = _rows(shot)
        self.assertEqual((w, h), (200, 150))
        self.assertGreater(rows[125][175], 220, "fixed overlay must stay aligned when scrolled")
        self.assertLess(rows[20][20], 40)

    def test_hidden_hud_empty_and_behind_overlays_are_ignored(self):
        cases = {
            "hidden attr": '<div hidden style="position:absolute;left:50px;top:40px;width:60px;height:60px;background:#fff"></div>',
            "display none": '<div style="display:none;position:absolute;left:50px;top:40px;width:60px;height:60px;background:#fff"></div>',
            "visibility hidden": '<div style="visibility:hidden;position:absolute;left:50px;top:40px;width:60px;height:60px;background:#fff"></div>',
            "opacity zero": '<div style="opacity:0;position:absolute;left:50px;top:40px;width:60px;height:60px;background:#fff"></div>',
            "empty transparent": '<div style="position:absolute;left:0;top:0;width:300px;height:200px;pointer-events:none"></div>',
            "behind z-index": '<div style="position:absolute;left:0;top:0;width:100px;height:100px;background:#fff;z-index:-1"></div>',
            "hud box": '<div id="__frontier_hud_box__" style="position:absolute;left:0;top:0;width:100px;height:100px;background:#fff"></div>',
            "hud container": '<div id="__frontier_hud__" style="position:absolute;left:0;top:0;width:100px;height:100px;background:#fff"></div>',
        }
        for name, overlay in cases.items():
            with self.subTest(name):
                html = (
                    f'<div id="wrap" style="position:relative;width:300px;height:200px">'
                    f'<img id="live-stream-img" src="{DARK_PNG_URI}" style="position:relative;z-index:0;display:block;width:200px;height:150px">'
                    f'{overlay}</div>'
                )
                out = self._run(
                    _set_body(html), WAIT_IMG, WRAP_SERIALIZE,
                    "window.__FRONTIER_HUD__.capture(document.getElementById('live-stream-img'), {}).then(r => ({tier:r.tier,calls:window.__serCalls,png:r.png}))",
                )[3]
                self.assertEqual(out["tier"], 1, name)
                self.assertEqual(out["calls"], 0, f"{name} must keep fast capMedia() path")
                _, _, rows = _rows(out)
                self.assertLess(rows[20][20], 40, name)

    def test_ancestor_serialize_failure_falls_back_to_cap_media(self):
        html = (
            f'<div id="wrap" style="position:relative;width:300px;height:200px">'
            f'<img id="live-stream-img" src="{DARK_PNG_URI}" style="display:block;width:200px;height:150px">'
            f'<canvas id="bev-minimap" width="60" height="60" style="position:absolute;left:140px;top:90px"></canvas>'
            f'</div>'
        )
        shot = self._run(
            _set_body(html), PAINT_CANVAS, WAIT_IMG,
            "window.XMLSerializer = function () { return { serializeToString() { throw new Error('serialize_boom'); } }; }; 0",
            "window.__FRONTIER_HUD__.capture(document.getElementById('live-stream-img'), {})",
        )[4]
        self.assertEqual(shot["tier"], 1)
        self.assertTrue(any("overlay composite failed:" in f and "fell back to media" in f for f in shot["failures"]), shot["failures"])
        w, h, rows = _rows(shot)
        self.assertEqual((w, h), (200, 150))
        self.assertLess(rows[120][170], 40, "fallback must return raw img PNG")

    def test_ancestor_svg_decode_failure_falls_back_to_cap_media(self):
        html = (
            f'<div id="wrap" style="position:relative;width:300px;height:200px">'
            f'<img id="live-stream-img" src="{DARK_PNG_URI}" style="display:block;width:200px;height:150px">'
            f'<canvas id="bev-minimap" width="60" height="60" style="position:absolute;left:140px;top:90px"></canvas>'
            f'</div>'
        )
        break_svg = (
            "const _Img = window.Image; window.Image = function () { const im = new _Img(); "
            "Object.defineProperty(im, 'src', { set(v) { if (String(v).indexOf('data:image/svg+xml') === 0) "
            "{ setTimeout(() => im.onerror && im.onerror(new Error('bad_svg')), 0); } else { "
            "Object.getOwnPropertyDescriptor(HTMLImageElement.prototype, 'src').set.call(this, v); } } }); return im; }; 0"
        )
        shot = self._run(
            _set_body(html), PAINT_CANVAS, WAIT_IMG, break_svg,
            "window.__FRONTIER_HUD__.capture(document.getElementById('live-stream-img'), {})",
        )[4]
        self.assertEqual(shot["tier"], 1)
        self.assertTrue(any("svg_decode_failed" in f and "fell back to media" in f for f in shot["failures"]), shot["failures"])
        w, h, rows = _rows(shot)
        self.assertEqual((w, h), (200, 150))
        self.assertLess(rows[120][170], 40)

    def test_picked_xo_img_without_cors_preserves_tier3_fetch_url(self):
        xo_url = f"http://127.0.0.1:{self.xo_srv.server_address[1]}/nocors.png"
        html = (
            f'<div id="wrap" style="position:relative;width:300px;height:200px">'
            f'<img id="live-stream-img" src="{xo_url}" style="display:block;width:200px;height:150px">'
            f'<canvas id="bev-minimap" width="60" height="60" style="position:absolute;left:140px;top:90px"></canvas>'
            f'</div>'
        )
        shot = self._run(
            _set_body(html), PAINT_CANVAS, WAIT_IMG,
            "window.__FRONTIER_HUD__.capture(document.getElementById('live-stream-img'), {})",
        )[3]
        self.assertEqual(shot["tier"], 5)
        self.assertEqual(shot["fetch_url"], xo_url)
        self.assertIsNone(shot["png"])

    def test_picked_canvas_composites_underlying_sibling_img(self):
        """OBS-179-1: picking a transparent canvas stacked above an <img> composites both layers cropped to canvas rect."""
        draw_corner = (
            "const c = document.getElementById('interactive-canvas'); const x = c.getContext('2d'); "
            "x.clearRect(0, 0, c.width, c.height); x.fillStyle = '#ffffff'; x.fillRect(10, 10, 40, 40); 0"
        )
        html = (
            f'<div id="stage" style="position:relative;width:300px;height:200px">'
            f'<img id="live-stream-img" src="{DARK_PNG_URI}" style="position:absolute;left:0;top:0;width:200px;height:150px">'
            f'<canvas id="interactive-canvas" width="200" height="150" style="position:absolute;left:0;top:0;width:200px;height:150px;z-index:2"></canvas>'
            f'</div>'
        )
        shot = self._run(
            _set_body(html), draw_corner, WAIT_IMG,
            "window.__FRONTIER_HUD__.capture(document.getElementById('interactive-canvas'), {})",
        )[3]
        self.assertEqual((shot["tier"], shot["failures"]), (1, []))
        self.assertEqual(shot["rect"], {"x": 0, "y": 0, "w": 200, "h": 150})
        w, h, rows = _rows(shot)
        self.assertEqual((w, h), (200, 150))
        self.assertGreater(rows[25][25], 220, "canvas stroke must remain visible")
        self.assertLess(rows[120][150], 40, "underlying dark <img> must show through transparent canvas")

    def test_picked_canvas_without_underlying_media_keeps_fast_path(self):
        html = (
            '<div id="stage" style="position:relative;width:300px;height:200px">'
            '<img id="live-stream-img" src="' + DARK_PNG_URI + '" style="display:none;width:200px;height:150px">'
            '<canvas id="interactive-canvas" width="100" height="80" style="position:absolute;left:0;top:0;width:100px;height:80px"></canvas>'
            '</div>'
        )
        paint = (
            "const c = document.getElementById('interactive-canvas'); const x = c.getContext('2d'); "
            "x.fillStyle = '#ffffff'; x.fillRect(0, 0, c.width, c.height); 0"
        )
        out = self._run(
            _set_body(html), paint, WRAP_SERIALIZE,
            "window.__FRONTIER_HUD__.capture(document.getElementById('interactive-canvas'), {}).then(r => ({tier:r.tier,calls:window.__serCalls,png:r.png}))",
        )[3]
        self.assertEqual((out["tier"], out["calls"]), (1, 0))
        _, _, rows = _rows(out)
        self.assertGreater(rows[20][20], 220)

    def test_picked_canvas_svg_decode_failure_falls_back_to_media(self):
        draw_white = (
            "const c = document.getElementById('interactive-canvas'); const x = c.getContext('2d'); "
            "x.fillStyle = '#ffffff'; x.fillRect(10, 10, 50, 50); 0"
        )
        html = (
            f'<div id="stage" style="position:relative;width:300px;height:200px">'
            f'<img id="live-stream-img" src="{DARK_PNG_URI}" style="position:absolute;left:0;top:0;width:200px;height:150px">'
            f'<canvas id="interactive-canvas" width="200" height="150" style="position:absolute;left:0;top:0;width:200px;height:150px;z-index:2"></canvas>'
            f'</div>'
        )
        break_svg = (
            "const _Img = window.Image; window.Image = function () { const im = new _Img(); "
            "Object.defineProperty(im, 'src', { set(v) { if (String(v).indexOf('data:image/svg+xml') === 0) "
            "{ setTimeout(() => im.onerror && im.onerror(new Error('bad_svg')), 0); } else { "
            "Object.getOwnPropertyDescriptor(HTMLImageElement.prototype, 'src').set.call(this, v); } } }); return im; }; 0"
        )
        shot = self._run(
            _set_body(html), draw_white, WAIT_IMG, break_svg,
            "window.__FRONTIER_HUD__.capture(document.getElementById('interactive-canvas'), {})",
        )[4]
        self.assertEqual(shot["tier"], 1)
        self.assertTrue(any("svg_decode_failed" in f and "fell back to media" in f for f in shot["failures"]), shot["failures"])
        _, _, rows = _rows(shot)
        self.assertGreater(rows[25][25], 220)


if __name__ == "__main__":
    unittest.main()
