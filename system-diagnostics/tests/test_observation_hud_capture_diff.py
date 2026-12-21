#!/usr/bin/env python3
"""Chrome-gated tests for OBS-027: a capture writes only the styles that matter, the picture stays the same as when every style
is written (the fallback when the defaults iframe is blocked), and the tab freezes far less. Skips without Chrome."""
import base64
import json
import unittest

from test_observation_hud_capture import _chrome_available, decode_gray
from test_observation_hud_capture_forms import WATCH_XML
from test_observation_hud_capture_xml import HudPageMixin

HUD = "window.__FRONTIER_HUD__"
# Without the iframe's document there are no defaults, so every style is written.
BLOCK_IFRAME = "Object.defineProperty(HTMLIFrameElement.prototype, 'contentDocument', { configurable: true, get: () => null }); 0"
SHOT = f"""{HUD}.capture(null, {{ full: true }}).then(r => ({{ tier: r.tier, failures: r.failures, png: r.png, xml: window.__xml.length,
  frames: document.querySelectorAll('iframe').length }}))"""
LINKED = "<link rel=stylesheet href='data:text/css,%s'>"
# name -> markup whose picture breaks if a needed style is left out.
CASES = {
    "linked sheet puts the default back": "<style>.a{display:flex;color:red;font-style:italic}</style>"
        + LINKED % "div.a{display:block;color:black;font-style:normal}" + "<div class=a><b>one</b> <b>two</b></div>",
    "style rule with !important, overridden": "<style>.a{float:right!important}</style>" + LINKED % "div.a{float:none!important}" + "<div class=a>text</div>",
    "button inherits spacing": "<div style='letter-spacing:6px;text-transform:uppercase;line-height:40px'>"
        "<button style='letter-spacing:inherit;text-transform:inherit;line-height:inherit'>open</button><button>plain</button></div>",
    "nested list like an outer one": "<ul><li>a<ul style='list-style:disc;margin:16px 0'><li>b<ol><li>c</li></ol></li></ul></li></ul>",
    "table cells": "<table border=1 cellpadding=9><tr style='height:60px'><td style='vertical-align:baseline;padding:1px'>a</td><td>b</td><th>c</th></tr></table>",
    "flex child that may shrink": "<div style='display:flex;flex-direction:column;height:50px;width:120px'>"
        "<p style='min-height:0;height:auto;margin:0;background:#ccc'>a<br>b<br>c<br>d</p></div><div style='display:flex;width:90px'>"
        "<p style='min-width:0;width:50%;margin:0;background:#999'>Unbreakableword</p><i>Anotherword</i></div>",
    "text color borders": "<div style='color:#c00;-webkit-text-fill-color:#00c'><p style='border:4px solid;text-decoration:underline'>x"
        "<i style='color:#0a0;border:3px solid;-webkit-text-fill-color:#0a0'>y</i></p></div>",
    "svg attributes overridden": "<style>.k{fill:black;stroke:none}</style><svg width=80 height=40><g fill=red stroke=blue>"
        "<rect width=30 height=30 /></g><g><rect class=k fill=lime x=40 width=30 height=30 /></g></svg>",
    "small text already at its default size": "<div style='font-size:13.3333px'>a<small style='font-size:13.3333px'>b</small></div>",
    "bold inside bold": "<b style='font-size:20px'>a<b style='font-weight:700'>b</b><small style='font-size:20px'>c</small></b>",
    "margins after a font size change": "<div style='font-size:30px'><p style='margin:16px 0'>a</p><h2 style='margin:19.92px 0;font-size:24px'>b</h2></div>",
    "form fields": "<fieldset disabled><input value=a><select><option>x</option></select></fieldset><input type=checkbox checked><textarea>t</textarea>",
    "legacy attributes": "<p align=right>a</p><table bgcolor=yellow width=200><tr><td style='background:none' bgcolor=red>b</td></tr></table>",
    "hidden and popover": "<p hidden style='display:block'>a</p><div popover style='display:block'>b</div>",
}
PSEUDO = ("<style>:root{--c:rgb(0,0,0)} @media all{.p, .p::before{content:'';display:block;width:80px;height:40px;background:var(--c)}}"
          " .p{background:none!important}</style><div class=p></div>")
# Long tasks under 5 ms apart are one freeze: the browser splits a single block into several entries.
FREEZE = f"""(async () => {{ const long = []; const po = new PerformanceObserver(l => long.push(...l.getEntries()));
  po.observe({{ type: 'longtask' }}); const r = await {HUD}.capture(null, {{ full: true, maxPixels: 1e6 }});
  await new Promise(k => setTimeout(k, 300)); po.disconnect(); let longest = 0, from = 0, end = -10;
  for (const e of long.sort((a, b) => a.startTime - b.startTime)) {{
    if (e.startTime - end >= 5) from = e.startTime; end = Math.max(end, e.startTime + e.duration); longest = Math.max(longest, end - from); }}
  return {{ longest, xml: window.__xml.length, tier: r.tier, visible: document.visibilityState }}; }})()"""
# OBS-033: icon then label in an inline-flex button, widths with a fraction of a pixel. Did not reproduce here (2026-12-21).
ICON_BUTTON = ("<button style='display:inline-flex;align-items:center;gap:6px;padding:4px 8px;background:#fff;color:#000;border:0;"
               "font:{}px sans-serif;letter-spacing:{}px'><svg width=12 height=12><rect width=12 height=12 /></svg>"
               "<span>Hidden from students</span></button>")
LABEL = f"""Promise.all([...bad.querySelectorAll('button')].map(b => {HUD}.capture(b, {{}}).then(r => {{
  const br = b.getBoundingClientRect(), sr = b.querySelector('span').getBoundingClientRect();
  return {{ tier: r.tier, png: r.png, right: sr.right - br.left, bottom: sr.bottom - br.top }}; }})))"""
# OBS-028: a white icon path picked on its own, over a dark ancestor background.
SVG_PART = ("<div style='background:#222;padding:10px'><svg width=40 height=40 viewBox='0 0 24 24' style='fill:#fff'>"
            "<path id=part d='M4 4h16v16H4z' /></svg></div>")
PART = f"""{HUD}.capture(document.getElementById('part'), {{}}).then(r => ({{ tier: r.tier, tag: r.tag, png: r.png }}))"""
MANY = """bad.innerHTML = `<section style="display:flex;padding:4px"><div><h4>Course</h4><p>Unit <b>one</b> text</p><a href="#">Open</a></div>
  <div><button>Go</button><ul><li>one</li><li>two</li></ul></div></section>`.repeat(500); 0"""


def _fill(markup):
    """Set the markup and wait for its linked sheets."""
    return (f"bad.innerHTML = {json.dumps(markup)}; Promise.all([...bad.querySelectorAll('link')].map(l => l.sheet ||"
            " new Promise(k => { l.onload = l.onerror = k; }))).then(() => 0)")


@unittest.skipUnless(_chrome_available(), "Chrome/Chromium not available")
class HudCaptureDiff(HudPageMixin, unittest.TestCase):
    def test_picture_is_the_same_as_when_every_style_is_written(self):
        for name, markup in CASES.items():
            with self.subTest(name):
                small, _, full = self._run(_fill(markup), WATCH_XML, SHOT, BLOCK_IFRAME, SHOT)[2:]
                for shot in (small, full):
                    self.assertEqual((shot["tier"], shot["failures"], shot["frames"]), (1, [], 0))
                self.assertLess(small["xml"], full["xml"] * 0.6, "styles were not left out")
                self.assertTrue(small["png"] == full["png"], "the picture changed")

    def test_pseudo_element_with_a_variable_is_painted_and_other_rules_are_not_carried(self):
        shot, xml = self._run(_fill(PSEUDO), WATCH_XML, SHOT, "window.__xml")[2:]
        _, _, rows = decode_gray(base64.b64decode(shot["png"].split(",", 1)[1]))
        self.assertLess(rows[120][40], 20, "::before not painted")  # the fixture's black block ends at y=100
        self.assertGreater(rows[120][120], 235)
        self.assertNotIn("background: none", xml)

    def test_failed_capture_leaves_no_iframe(self):
        left = self._run("window.getComputedStyle = () => { throw new Error('boom'); }; 0",
                         f"{HUD}.capture(null, {{ full: true }}).then(r => [r.tier, document.querySelectorAll('iframe').length])")[1]
        self.assertEqual(left, [5, 0])

    def test_icon_and_label_button_keeps_the_label_on_one_line(self):
        markup = "".join(ICON_BUTTON.format(fs, ls) for fs in (12.3, 13.33, 14.3, 15.55, 17.9) for ls in (0, 0.37))
        for mode in ("diff", "every style"):
            shots = self._run(f"bad.innerHTML = {json.dumps(markup)}; 0", *([BLOCK_IFRAME] if mode != "diff" else []), LABEL)[-1]
            for i, shot in enumerate(shots):
                with self.subTest(mode=mode, button=i):
                    _, _, rows = decode_gray(base64.b64decode(shot["png"].split(",", 1)[1]))
                    dark = [(x, y) for y, row in enumerate(rows) for x, v in enumerate(row) if v < 128]
                    self.assertEqual(shot["tier"], 1)
                    self.assertGreater(max(x for x, _ in dark), shot["right"] - 4, "label wrapped: its end moved left")
                    self.assertLessEqual(max(y for _, y in dark), shot["bottom"], "label wrapped: a second line")

    def test_picked_svg_part_shoots_its_svg(self):
        shot = self._run(f"bad.innerHTML = {json.dumps(SVG_PART)}; 0", PART)[1]
        self.assertEqual((shot["tier"], shot["tag"]), (1, "svg"))
        w, h, rows = decode_gray(base64.b64decode(shot["png"].split(",", 1)[1]))
        self.assertEqual((w, h), (40, 40))
        self.assertGreater(rows[20][20], 235, "icon not drawn")  # the white square covers 4..20 of 24
        self.assertLess(rows[1][1], 60, "ancestor background not painted")

    def test_longest_block_is_much_shorter(self):
        small, _, full = self._run(MANY, WATCH_XML, FREEZE, BLOCK_IFRAME, FREEZE)[2:]
        self.assertEqual((small["tier"], full["tier"], small["visible"]), (1, 1, "visible"))
        self.assertLess(small["xml"], full["xml"] * 0.25)
        self.assertLess(small["longest"], full["longest"] * 0.5, (small, full))


if __name__ == "__main__":
    unittest.main()
