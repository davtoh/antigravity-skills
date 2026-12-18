#!/usr/bin/env python3
"""Chrome-gated tests for OBS-028 and OBS-029: a picked element keeps the background its ancestors paint, and text keeps the web
font the page loaded, so it does not wrap. The web font is built here: every letter is a thin box. Skips without Chrome."""
import base64
import json
import struct
import threading
import unittest
from http.server import ThreadingHTTPServer

from _cdp_page import stop_servers
from test_observation_hud_capture import _chrome_available, _Handler, decode_gray
from test_observation_hud_capture_xml import HudPageMixin

HUD = "window.__FRONTIER_HUD__"
PICK = HUD + ".capture(document.getElementById('t'), {})"
NO_RULE = 'font "%s" not captured: no readable @font-face rule'


def narrow_font():
    """A minimal TrueType font: A-Z, a-z are a 100/1000 em wide box inside a 200/1000 em advance (fallback fonts are far wider)."""
    box = struct.pack(">hhhhhHH", 1, 50, 0, 150, 700, 3, 0) + bytes([1] * 4) + struct.pack(">8h", 50, 0, 100, 0, 0, 700, 0, -700)
    box += b"\0" * (-len(box) % 4)
    ids = [2 if c == 0x20 else 1 if c >= 0x41 else 0 for c in range(0x20, 0x7B)]
    # cmap format 4 (the only one Chrome takes for Unicode): one run of characters plus the closing 0xFFFF segment
    cells = struct.pack(f">14H2H{len(ids)}H", 4, 32 + 2 * len(ids), 0, 4, 4, 1, 0, 0x7A, 0xFFFF, 0, 0x20, 0xFFFF, 0, 1, 4, 0, *ids)
    names = [(i, t.encode("utf-16-be")) for i, t in ((1, "Narrow"), (2, "Regular"), (3, "Narrow1"), (4, "Narrow"), (6, "Narrow"))]
    recs, data = b"", b""
    for i, text in names:
        recs += struct.pack(">6H", 3, 1, 0x409, i, len(text), len(data))
        data += text
    tables = {
        b"OS/2": struct.pack(">HhHHH11h10s4L4sHHHhhhHHLLhhHHH", 4, 200, 400, 5, 0, *[100] * 10, 0, b"\0" * 10, 1, 0, 0, 0, b"TEST", 64, 0x20, 0x7A,
                             800, -200, 0, 800, 200, 1, 0, 500, 700, 0, 32, 1),
        b"cmap": struct.pack(">HHHHL", 0, 1, 3, 1, 12) + cells,
        b"glyf": box,
        b"head": struct.pack(">LLLLHHqqhhhhHHhhh", 0x10000, 0x10000, 0, 0x5F0F3CF5, 3, 1000, 0, 0, 50, 0, 150, 700, 0, 8, 2, 1, 0),
        b"hhea": struct.pack(">LhhhHhhhhhh8xhH", 0x10000, 800, -200, 0, 200, 50, 50, 150, 1, 0, 0, 0, 3),
        b"hmtx": struct.pack(">HhHhHh", 200, 0, 200, 50, 200, 0),
        b"loca": struct.pack(">4L", 0, 0, len(box), len(box)),
        b"maxp": struct.pack(">L14H", 0x10000, 3, 4, 1, 0, 0, 2, 0, 0, 0, 0, 0, 0, 0, 0),
        b"name": struct.pack(">HHH", 0, len(names), 6 + 12 * len(names)) + recs + data,
        b"post": struct.pack(">LLhhLLLLL", 0x30000, 0, 0, 0, 0, 0, 0, 0, 0),
    }
    return _sfnt(tables)


def _sfnt(tables):
    out, body, pos = struct.pack(">LHHHH", 0x10000, len(tables), 128, 3, len(tables) * 16 - 128), b"", 12 + 16 * len(tables)
    for tag, data in sorted(tables.items()):
        padded = data + b"\0" * (-len(data) % 4)
        total = sum(struct.unpack(f">{len(padded) // 4}L", padded)) & 0xFFFFFFFF
        out += tag + struct.pack(">LLL", total, pos + len(body), len(data))
        body += padded
    return out + body


class _FontHandler(_Handler):
    """Another site. `/font*` may always be read; `/locked*` loads as a font or sheet but script may not read it."""
    asked = []  # paths requested by script (fetch), not by the page itself

    def do_GET(self):
        path, dest = self.path.split("?")[0], self.headers.get("Sec-Fetch-Dest")
        if dest == "empty":
            type(self).asked.append(path)
        font = path.endswith(".ttf")
        target = "locked.ttf" if "lockedfont" in path else "font.ttf"
        body = FONT if font else f"@font-face{{font-family:Far;src:url({target})}}".encode()
        self.send_response(200)
        self.send_header("Content-Type", "font/ttf" if font else "text/css")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if dest == "font" or not path.startswith("/locked"):
            self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)


FONT = narrow_font()
# Room below the text: wrapped lines would otherwise fall outside the picture and go unnoticed.
WORDS = "<div id=t style='width:130px;padding-bottom:90px;font:20px/30px %s;background:#fff;color:#000'>mmmm mmmm mmmm mmmm</div>"


def _rows(shot):
    return decode_gray(base64.b64decode(shot["png"].split(",", 1)[1]))[2]


def _lines(rows):
    """Number of text lines: runs of pixel rows that hold something dark."""
    dark = [min(row) < 100 for row in rows]
    return sum(1 for i, d in enumerate(dark) if d and not (i and dark[i - 1]))


@unittest.skipUnless(_chrome_available(), "Chrome/Chromium not available")
class HudCaptureBackground(HudPageMixin, unittest.TestCase):
    def _pick(self, markup):
        shot = self._run(f"bad.innerHTML = {json.dumps(markup)}; 0", PICK)[1]
        self.assertEqual(shot["tier"], 1, shot["failures"])
        return shot["failures"], _rows(shot)

    def _alpha(self, markup):
        """Alpha of the first pixel: decode_gray drops it."""
        return self._run(f"bad.innerHTML = {json.dumps(markup)}; 0", PICK + """.then(r => new Promise(ok => { const i = new Image();
          i.onload = () => { const c = document.createElement('canvas'), x = c.getContext('2d'); x.drawImage(i, 0, 0);
            ok(x.getImageData(0, 0, 1, 1).data[3]); }; i.src = r.png; }))""")[1]

    def test_nearest_solid_ancestor_is_behind_the_element(self):
        cases = {  # markup -> gray level expected at the first pixel
            "solid": ("<div style='background:#fff'><div style='background:#333'><p><b id=t>white</b></p></div></div>", 51),
            "half transparent over solid": ("<div style='background:#000'><div style='background:rgba(255,255,255,.5)'><b id=t>x</b></div></div>", 128),
            "no background anywhere": ("<style>body{background:none!important}</style><b id=t>x</b>", 255),
            "own background wins": ("<div style='background:#333'><p id=t style='background:#999;height:20px'>x</p></div>", 153),
            "scrolled out of its scroller": ("<div style='background:#333;height:40px;overflow:auto'><p id=t style='margin:0;height:300px'></p></div>", 51),
            "ancestor that does not cover it": ("<div style='background:#999'><div style='background:#333;height:10px;width:10px'>"
                                                "<p id=t style='margin:0 0 0 50px;width:40px;height:10px'></p></div></div>", 153),
        }
        for name, (markup, gray) in cases.items():
            with self.subTest(name):
                failures, rows = self._pick(markup)
                self.assertEqual(failures, [])
                self.assertAlmostEqual(rows[0][0], gray, delta=2)
                self.assertAlmostEqual(rows[-1][0], gray, delta=2)
                self.assertEqual(self._alpha(markup), 255)

    def test_gradient_lines_up_and_an_image_is_reported(self):
        box = "<div style='width:200px;height:50px;background:%s'><p id=t style='margin:0 0 0 150px;width:50px;height:50px'></p></div>"
        failures, rows = self._pick(box % "linear-gradient(90deg,#fff 50%,#000 50%)")
        self.assertEqual((failures, rows[25][25]), ([], 0))
        failures, rows = self._pick(box % "#333 url(/xo.png)")
        self.assertEqual((failures, rows[25][25]), (["background image behind the element not captured"], 51))

    def test_page_is_not_changed(self):
        before, _, after = self._run("bad.innerHTML = '<p><b id=t>x</b></p>'; document.documentElement.outerHTML", PICK + ".then(() => 0)",
                                     "document.documentElement.outerHTML")
        self.assertEqual(before, after)


@unittest.skipUnless(_chrome_available(), "Chrome/Chromium not available")
class HudCaptureFonts(HudPageMixin, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.far = ThreadingHTTPServer(("127.0.0.1", 0), _FontHandler)
        threading.Thread(target=cls.far.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        stop_servers(cls.far)

    def setUp(self):
        _FontHandler.asked = []

    def _shots(self, head, family, *after, body=WORDS):
        """Load the fonts in `head`, show the words, capture; returns the values from the capture on."""
        head = head.replace("FAR", f"http://127.0.0.1:{self.far.server_address[1]}")
        ready = (f"bad.innerHTML = {json.dumps(head + body % family)}; Promise.all([...bad.querySelectorAll('link')].map(l => l.sheet ||"
                 " new Promise(k => { l.onload = l.onerror = k; }))).then(() => { t.offsetWidth; return document.fonts.ready; })"
                 ".then(() => [t.offsetHeight, [...document.fonts].filter(f => f.status === 'loaded').length])")
        (height, loaded), *rest = self._run(ready, *after or (PICK,))
        return height, loaded, rest

    def _assert_one_line(self, head, family, faces=1):
        height, loaded, (shot,) = self._shots(head, family)
        self.assertEqual((height, loaded), (120, faces), "the page itself must show one line in the web font")
        self.assertEqual((shot["tier"], shot["failures"]), (1, []))
        self.assertEqual(_lines(_rows(shot)), 1, "text wrapped: the web font was not used")

    def test_captured_text_keeps_its_line_count(self):
        data = "data:font/ttf;base64," + base64.b64encode(FONT).decode()
        face = "@font-face{font-family:%s;src:url(FAR/font.ttf)%s}"
        cases = {
            "style element": ("<style>" + face % ("Near", "") + "</style>", "Near"),
            "descriptors and a quoted name": ("<style>" + face % ("'My Font'", " format('truetype');font-weight:400;font-style:normal;unicode-range:U+20-7F") + "</style>", '"My Font"'),
            "inside @media": ("<style>@media all{" + face % ("Near", "") + "}</style>", "Near"),
            "data URL": (f"<style>@font-face{{font-family:Near;src:url({data})}}</style>", "Near"),
            "older formats listed first": ("<style>@font-face{font-family:Near;src:url(FAR/locked.eot) format('embedded-opentype'),url(FAR/font.ttf)}</style>", "Near"),
            "sheet of another site, relative file": ("<link rel=stylesheet href='FAR/font.css'>", "Far"),
        }
        for name, (head, family) in cases.items():
            with self.subTest(name):
                self._assert_one_line(head, family)

    def test_only_the_weight_in_use_is_fetched_and_only_once(self):
        head = ("<style>@font-face{font-family:Near;src:url(FAR/font.ttf)} @font-face{font-family:Near;font-weight:700;src:url(FAR/font-bold.ttf)}</style>")
        _, loaded, (first, second) = self._shots(head, "Near", PICK, PICK)
        self.assertEqual((loaded, first["failures"], second["failures"]), (1, [], []))
        self.assertEqual(_FontHandler.asked, ["/font.ttf"])
        self.assertEqual(first["png"], second["png"])

    def test_bold_and_regular_files_are_both_embedded(self):
        head = ("<style>@font-face{font-family:Near;src:url(FAR/font.ttf)} @font-face{font-family:Near;font-weight:bold;src:url(FAR/font-bold.ttf)}</style>")
        _, loaded, (shot,) = self._shots(head, "Near", body=WORDS.replace("mmmm</div>", "<b>mmmm</b></div>"))
        self.assertEqual((loaded, shot["failures"], _lines(_rows(shot))), (2, [], 1))
        self.assertEqual(sorted(_FontHandler.asked), ["/font-bold.ttf", "/font.ttf"])

    def test_font_that_cannot_be_read_leaves_a_note(self):
        cases = {
            "file blocked": ("<style>@font-face{font-family:Near;src:url(FAR/locked.ttf)}</style>", "Near", 'font "Near" not captured: TypeError Failed to fetch'),
            "sheet blocked": ("<link rel=stylesheet href='FAR/locked.css'>", "Far", NO_RULE % "Far"),
        }
        for name, (head, family, note) in cases.items():
            with self.subTest(name):
                height, loaded, (shot,) = self._shots(head, family)
                self.assertEqual((height, loaded), (120, 1))
                self.assertEqual((shot["tier"], shot["failures"]), (1, [note]))
                self.assertTrue(shot["png"])

    def test_font_made_by_script_leaves_a_note(self):
        made = "const f = new FontFace('Made', Uint8Array.from(atob(%s), c => c.charCodeAt(0))); document.fonts.add(f); f.load().then(() => 0)" % json.dumps(
            base64.b64encode(FONT).decode())
        shot = self._shots("", "Made", made, PICK)[2][1]
        self.assertEqual((shot["tier"], shot["failures"]), (1, [NO_RULE % "Made"]))

    def test_nothing_is_fetched_without_web_fonts(self):
        count = "window.fetch = () => { window.__fetched = true; return Promise.reject(new Error('no')); }; %s.rawFetch = window.fetch; 0" % HUD
        _, loaded, (_, shot, fetched) = self._shots("<style>@font-face{font-family:Unused;src:url(FAR/font.ttf)}</style>", "Arial", count, PICK, "!!window.__fetched")
        self.assertEqual((loaded, shot["tier"], shot["failures"], fetched), (0, 1, [], False))


if __name__ == "__main__":
    unittest.main()
