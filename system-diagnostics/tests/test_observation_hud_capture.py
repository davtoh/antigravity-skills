"""Chrome-gated tests for hud_capture.js (tiers 1, 2, 5). Skips without Chrome. Standard library only."""
import asyncio
import base64
import json
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import observation_assets  # noqa: E402
from cdp_chrome import find_chrome_executable  # noqa: E402
from cdp_inspect import read_port_file  # noqa: E402
from cdp_transport import CDPSession, connect_ws  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "capture_fixture.html"
MAX_MEAN_DIFF = 12.0  # mean absolute grayscale difference (0..255) vs the CDP baseline


def _chrome_available():
    try:
        return Path(find_chrome_executable()).exists()
    except Exception:
        return False


def wait_debug_port(profile, proc, timeout_s=25.0):
    """Debug port of a just-launched Chrome; stops Chrome and skips if none appears (tearDownClass does not run then).

    Uses the production reader: on Windows the port file is briefly unreadable (PermissionError) while Chrome writes it.
    """
    found = asyncio.run(read_port_file(profile, timeout_s))
    if found:
        return found[0]
    proc.terminate()
    proc.wait(timeout=15)
    raise unittest.SkipTest("Chrome did not expose a debug port")


def _solid_png(w=200, h=100, rgb=(30, 140, 200)):
    raw = b"".join(b"\x00" + bytes(rgb) * w for _ in range(h))
    def chunk(tag, data):
        body = tag + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


def decode_gray(png):
    """Decode a non-interlaced 8-bit PNG (RGB/RGBA/gray) into (w, h, rows of grayscale ints)."""
    pos, idat, hdr = 8, b"", None
    while pos < len(png):
        n, tag = struct.unpack(">I4s", png[pos:pos + 8])
        data = png[pos + 8:pos + 8 + n]
        if tag == b"IHDR":
            hdr = struct.unpack(">IIBBBBB", data)
        elif tag == b"IDAT":
            idat += data
        pos += 12 + n
    w, h, depth, ctype = hdr[0], hdr[1], hdr[2], hdr[3]
    bpp = {0: 1, 2: 3, 4: 2, 6: 4}[ctype]
    if depth != 8 or hdr[6] != 0:
        raise ValueError("unsupported PNG")
    raw, stride, prev, rows, p = zlib.decompress(idat), w * bpp, bytearray(w * bpp), [], 0
    for _ in range(h):
        ft, line, p = raw[p], bytearray(raw[p + 1:p + 1 + stride]), p + 1 + stride
        for i in range(stride):
            a = line[i - bpp] if i >= bpp else 0
            b, c = prev[i], (prev[i - bpp] if i >= bpp else 0)
            if ft == 1:
                line[i] = (line[i] + a) & 255
            elif ft == 2:
                line[i] = (line[i] + b) & 255
            elif ft == 3:
                line[i] = (line[i] + (a + b) // 2) & 255
            elif ft == 4:
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                line[i] = (line[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        prev = line
        step = bpp if ctype in (0, 4) else bpp
        rows.append([line[x * step] if bpp < 3 else (line[x * bpp] * 3 + line[x * bpp + 1] * 6 + line[x * bpp + 2]) // 10 for x in range(w)])
    return w, h, rows


def mean_diff(a, b):
    wa, ha, ra = decode_gray(a)
    wb, hb, rb = decode_gray(b)
    w, h = min(wa, wb), min(ha, hb)
    total = sum(abs(ra[y][x] - rb[y][x]) for y in range(h) for x in range(w))
    return total / float(w * h), (wa, ha), (wb, hb)


def assert_close(case, out, base):
    got = base64.b64decode(out["png"].split(",", 1)[1])
    diff, size_got, size_base = mean_diff(base, got)
    case.assertLess(diff, MAX_MEAN_DIFF, (diff, size_got, size_base))


class _Handler(BaseHTTPRequestHandler):
    cors = False
    root_png = _solid_png()

    def log_message(self, *args):
        pass

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/fixture.html":
            body, ctype = FIXTURE.read_bytes(), "text/html"
        elif path in ("/xo.png", "/nocors.png"):
            body, ctype = self.root_png, "image/png"
        else:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        if type(self).cors and path == "/xo.png":
            self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)


def _serve(cors):
    handler = type("H", (_Handler,), {"cors": cors})
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


class WaitDebugPortTests(unittest.TestCase):
    """No Chrome needed: the port file is faked."""

    def setUp(self):
        self.profile = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.profile, True)

    def test_retries_while_the_port_file_is_locked(self):
        (self.profile / "DevToolsActivePort").touch()
        proc = mock.Mock()
        reads = [PermissionError(13, "Permission denied"), "", "9333\n/devtools/browser/x\n"]
        with mock.patch.object(Path, "read_text", side_effect=reads):
            self.assertEqual(wait_debug_port(self.profile, proc), 9333)
        proc.terminate.assert_not_called()

    def test_missing_port_stops_chrome_and_skips(self):
        proc = mock.Mock()
        with self.assertRaises(unittest.SkipTest):
            wait_debug_port(self.profile, proc, timeout_s=0.1)
        proc.terminate.assert_called_once()


@unittest.skipUnless(_chrome_available(), "Chrome/Chromium not available")
class HudCaptureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.main, cls.cross = _serve(False), _serve(True)
        cls.profile = Path(tempfile.mkdtemp()).resolve()
        cls.proc = subprocess.Popen(
            [find_chrome_executable(), "--headless=new", "--remote-debugging-port=0", f"--user-data-dir={cls.profile}",
             "--no-first-run", "--hide-scrollbars", "--autoplay-policy=no-user-gesture-required", "about:blank"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        cls.port = wait_debug_port(cls.profile, cls.proc)
        cls.hud_js = observation_assets.hud_bundle()

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        cls.proc.wait(timeout=15)
        cls.main.shutdown()
        cls.cross.shutdown()
        shutil.rmtree(cls.profile, ignore_errors=True)

    def _run(self, sel, full=False, dpr=1, xo="/xo.png", gate=True, probe=None):
        return asyncio.run(self._run_async(sel, full, dpr, xo, gate, probe))

    async def _run_async(self, sel, full, dpr, xo, gate, probe=None):
        tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{self.port}/json"))
        cdp = CDPSession(await connect_ws(next(t for t in tabs if t["type"] == "page")["webSocketDebuggerUrl"]))
        ev = lambda e: cdp.send("Runtime.evaluate", {"expression": e, "returnByValue": True, "awaitPromise": True})  # noqa: E731
        await cdp.send("Page.enable")
        await cdp.send("Emulation.setDeviceMetricsOverride", {"width": 800, "height": 700, "deviceScaleFactor": dpr, "mobile": False})
        url = f"http://127.0.0.1:{self.main.server_address[1]}/fixture.html?xp={self.cross.server_address[1]}&xo={xo}"
        await cdp.send("Page.navigate", {"url": url})
        for _ in range(80):
            await asyncio.sleep(0.25)
            if (await ev("window.fixtureReady&&fixtureReady()"))["result"].get("value"):
                break
        await ev(f"window.__FRONTIER_DEBUG__={'true' if gate else 'false'};window.__FRONTIER_OBS_ENDPOINT__='/x/observation'")
        await ev(self.hud_js)
        await asyncio.sleep(0.5)
        target = "null" if full else f"document.querySelector('{sel}')"
        res = await ev(f"(window.__FRONTIER_HUD__||{{}}).capture ? window.__FRONTIER_HUD__.capture({target},{{full:{str(full).lower()}}}) : 'no-hud'")
        if probe:
            return (await ev(probe))["result"].get("value")
        out = res["result"].get("value")
        base = None
        if isinstance(out, dict) and out.get("png"):
            clip = await ev("(()=>{var d=document.documentElement,e=%s;if(!e)return{x:0,y:0,width:d.scrollWidth,height:d.scrollHeight,scale:1};"
                            "e.scrollIntoView();var r=e.getBoundingClientRect();return{x:r.left+scrollX,y:r.top+scrollY,width:r.width,height:r.height,scale:1}})()" % target)
            shot = await cdp.send("Page.captureScreenshot", {"format": "png", "clip": clip["result"]["value"], "captureBeyondViewport": True})
            base = base64.b64decode(shot["data"])
        return out, base

    def test_styled_element_tier1(self):
        out, base = self._run("#styled")
        self.assertEqual((out["tier"], out["failures"]), (1, []))
        assert_close(self, out, base)

    def test_svg_root_has_a_single_xmlns(self):
        """A duplicate xmlns is malformed XML: lenient Chrome parsers load it, strict ones fail with svg_decode_failed."""
        spy = ("(()=>{const d=Object.getOwnPropertyDescriptor(HTMLImageElement.prototype,'src');window.__svgs=[];"
               "Object.defineProperty(HTMLImageElement.prototype,'src',{configurable:true,get(){return d.get.call(this)},"
               "set(v){if(String(v).startsWith('data:image/svg+xml'))window.__svgs.push(decodeURIComponent(v.slice(v.indexOf(',')+1)));d.set.call(this,v)}})})();")
        with mock.patch.object(type(self), "hud_js", spy + self.hud_js):
            svgs = self._run("#styled", probe="window.__svgs")
        self.assertTrue(svgs, "no SVG was generated")
        for svg in svgs:
            root = re.search(r"<foreignObject[^>]*>(<[^>]*>)", svg).group(1)
            self.assertEqual(root.count("xmlns="), 1, root[:200])

    def test_canvas_tier1(self):
        out, base = self._run("#cv")
        self.assertEqual(out["tier"], 1)
        assert_close(self, out, base)

    def test_full_page(self):
        out, base = self._run(None, full=True)  # page holds a CORS-enabled cross-origin image, so tier 2
        self.assertEqual(out["tier"], 2, out["failures"])
        self.assertGreaterEqual(out["size"]["h"], 1400)
        assert_close(self, out, base)

    def test_dpr2_doubles_pixels(self):
        out, _ = self._run("#styled", dpr=2)
        self.assertEqual(out["dpr"], 2)
        self.assertGreaterEqual(out["size"]["w"], 2 * out["rect"]["w"])

    def test_cross_origin_with_cors_uses_tier2(self):
        out, base = self._run("#xo", xo="/xo.png")
        self.assertEqual(out["tier"], 2, out)
        self.assertTrue(out["png"])
        self.assertTrue(any("tier1" in f for f in out["failures"]), out["failures"])

    def test_cross_origin_without_cors_is_placeholder(self):
        out, _ = self._run("#xo", xo="/nocors.png")
        self.assertEqual(out["tier"], 5, out)
        self.assertIsNone(out["png"])
        self.assertTrue(out["failures"] and out["tag"] == "img")

    def test_gate_off_adds_nothing(self):
        out, _ = self._run("#styled", gate=False)
        self.assertEqual(out, "no-hud")


class BundleTests(unittest.TestCase):
    def test_bundle_includes_capture_before_drawer(self):
        js = observation_assets.hud_bundle()
        self.assertIn("H.capture = function", js)
        self.assertLess(js.index("H.capture = function"), js.index(Path(ROOT / "assets" / "hud_drawer.js").read_text().split("\n")[0][:40]))

    def test_capture_module_is_es5(self):
        src = (ROOT / "assets" / "hud_capture.js").read_text()
        for token in ("async ", "await ", "=>", "const ", "let "):
            self.assertNotIn(token, src)
        self.assertLessEqual(len(src.splitlines()), 300)


if __name__ == "__main__":
    unittest.main()
