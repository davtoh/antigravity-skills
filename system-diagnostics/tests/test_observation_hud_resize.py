#!/usr/bin/env python3
"""Chrome-gated OBS-013: after a window resize a dragged dialog keeps its gap to the nearest edges and stays on screen.

Real bundle, real mouse drags, real viewport changes over CDP. An undragged dialog keeps its stylesheet position."""
import asyncio
import json
import sys
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
import observation_assets  # noqa: E402
from cdp_transport import CDPSession, connect_ws  # noqa: E402
from test_observation_hud_capture import _chrome_available  # noqa: E402
from test_observation_hud_feedback_dom import FeedbackProbe  # noqa: E402

WIDE, SMALL, TINY = (1200, 900), (800, 600), (330, 200)
# Gaps from the dialog to each viewport edge, its height, and whether a drag position is set.
BOX = """(() => { const p = H.panelEl, r = p.getBoundingClientRect();
  return { left: r.left, top: r.top, right: innerWidth - r.right, bottom: innerHeight - r.bottom, height: r.height, dragged: !!p.style.left }; })()"""
BOOT = "localStorage.clear();window.__FRONTIER_DEBUG__=true;window.__FRONTIER_OBS_ENDPOINT__='/x/observation'"
OPEN = "(() => { window.H = window.__FRONTIER_HUD__; H.panelEl.querySelector('[data-a=toggle]').click(); return H.panelOpen; })()"


class ResizeProbe(FeedbackProbe):
    """Walks each scenario through the viewport sizes once and leaves the boxes in `cls.out`."""

    @classmethod
    async def _viewport(cls, size):
        await cls.cdp.send("Emulation.setDeviceMetricsOverride",
                           {"width": size[0], "height": size[1], "deviceScaleFactor": 1, "mobile": False})
        await cls._ev("new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => setTimeout(r, 30))))")
        assert await cls._ev("[innerWidth, innerHeight]") == list(size)

    @classmethod
    async def _resize(cls, size):
        await cls._viewport(size)
        return await cls._ev(BOX)

    @classmethod
    async def _fresh(cls):
        """Reload, so no HUD from the scenario before is still listening."""
        await cls.cdp.send("Page.navigate", {"url": cls.url})
        await cls._ev("new Promise(r => setTimeout(r, 300))")
        await cls._viewport(WIDE)
        await cls._ev(BOOT)
        await cls._ev(observation_assets.hud_bundle())
        await cls._ev(OPEN)

    @classmethod
    async def _drag_to(cls, left, top):
        """Drag by the title until the dialog's corner is at (left, top)."""
        x, y, dx, dy = await cls._ev(
            "(() => { const r = H.panelEl.querySelector('[data-a=title]').getBoundingClientRect(), p = H.panelEl.getBoundingClientRect();"
            f" return [r.left + 20, r.top + r.height / 2, {left} - p.left, {top} - p.top]; }})()")
        for kind, mx, my in (("mousePressed", x, y), ("mouseMoved", x + dx, y + dy), ("mouseReleased", x + dx, y + dy)):
            await cls.cdp.send("Input.dispatchMouseEvent",
                               {"type": kind, "x": mx, "y": my, "button": "left", "buttons": 1, "clickCount": 1})
        return await cls._ev(BOX)

    @classmethod
    async def _walk(cls, *sizes):
        return [await cls._resize(size) for size in sizes]

    @classmethod
    async def _probe(cls):
        tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{cls.port}/json"))
        cls.cdp = CDPSession(await connect_ws(next(t for t in tabs if t["type"] == "page")["webSocketDebuggerUrl"]))
        html = cls.profile / "page.html"
        html.write_text("<!doctype html><html><body><p>host</p></body></html>", encoding="utf-8")
        await cls.cdp.send("Page.enable")
        cls.url = html.as_uri()
        out = {}
        for name, left, top in (("right", 840, 600), ("left", 30, 40)):
            await cls._fresh()
            out[name] = [await cls._drag_to(left, top)] + await cls._walk(SMALL, WIDE, TINY, WIDE)
        await cls._fresh()
        out["undragged"] = [await cls._ev(BOX)] + await cls._walk(SMALL, WIDE)
        await cls._fresh()
        await cls._drag_to(860, 600)
        await cls._ev("H.panelEl.querySelector('[data-a=toggle]').click()")
        out["closed"] = [await cls._ev(BOX)] + await cls._walk(SMALL, WIDE)
        await cls._fresh()
        await cls._drag_to(840, 600)
        await cls._walk(TINY)  # pinned at (0, 0); away and back leaves it at the same place, but by choice
        await cls._drag_to(8, 0)
        out["redragged"] = [await cls._drag_to(0, 0)] + await cls._walk(WIDE)
        return out


@unittest.skipUnless(_chrome_available(), "Chrome/Chromium not available")
class HudResize(ResizeProbe, unittest.TestCase):
    def _same_gaps(self, boxes, *edges):
        for box in boxes[1:]:
            for edge in edges:
                self.assertAlmostEqual(box[edge], boxes[0][edge], delta=1.5, msg=(edge, boxes))

    def _on_screen(self, boxes, edges=("left", "top", "right", "bottom")):
        for box in boxes:
            self.assertGreaterEqual(min(box[e] for e in edges), -1, boxes)

    def test_right_side_dialog_follows_the_right_and_bottom_edges(self):
        start, small, wide, tiny, back = self.out["right"]
        self.assertTrue(start["dragged"])
        self._same_gaps([start, small, wide, back], "right", "bottom")
        self._on_screen([small, wide, back])
        self._on_screen([tiny], ("left", "top", "right"))

    def test_left_side_dialog_stays_at_the_left_and_top_edges(self):
        start, small, wide, tiny, back = self.out["left"]
        self._same_gaps([start, small, wide, back], "left", "top")
        self._on_screen([small, wide, back])
        self._on_screen([tiny], ("left", "top", "right"))

    def test_undragged_dialog_is_left_alone(self):
        self.assertEqual([b["dragged"] for b in self.out["undragged"]], [False] * 3)
        self._same_gaps(self.out["undragged"], "right", "bottom")

    def test_closed_pill_follows_without_being_squeezed(self):
        self._same_gaps(self.out["closed"], "right", "bottom", "height")

    def test_a_new_drag_replaces_the_remembered_edges(self):
        self._same_gaps(self.out["redragged"], "left", "top")


if __name__ == "__main__":
    unittest.main()
