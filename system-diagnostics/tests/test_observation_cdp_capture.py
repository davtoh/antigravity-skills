"""Chrome-gated end-to-end for screenshot tiers 3 (sidecar fetch) and 4 (CDP clip) on a cross-origin image without CORS.

Skips, not fails, when Chrome is absent. Chrome runs headless on an ephemeral port with an isolated profile.
Standard library only.
"""
import asyncio
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
import observation_cdp_capture as CC  # noqa: E402
import observation_fetch as F  # noqa: E402
import observation_screenshots as SS  # noqa: E402
import observation_store as S  # noqa: E402
from cdp_chrome import find_chrome_executable  # noqa: E402
from _cdp_page import run_on_page, stop_servers  # noqa: E402
from test_observation_hud_capture import _chrome_available, _serve, decode_gray, wait_debug_port  # noqa: E402

SOLID_GRAY = 114  # grayscale of the fixture's solid (30, 140, 200) cross-origin image
TOLERANCE = 15


@unittest.skipUnless(_chrome_available(), "Chrome/Chromium not available")
class CdpCaptureE2E(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.main, cls.cross = _serve(False), _serve(False)
        cls.profile = Path(tempfile.mkdtemp()).resolve()
        cls.proc = subprocess.Popen(
            [find_chrome_executable(), "--headless=new", "--remote-debugging-port=0", f"--user-data-dir={cls.profile}",
             "--no-first-run", "--hide-scrollbars", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        cls.port = wait_debug_port(cls.profile, cls.proc)
        try:
            run_on_page(cls.port, cls._open_fixture)
        except BaseException:  # tearDownClass does not run when setUpClass fails, so stop Chrome here
            cls.tearDownClass()
            raise

    @classmethod
    async def _open_fixture(cls, cdp):
        await cdp.send("Page.enable")
        await cdp.send("Emulation.setDeviceMetricsOverride", {"width": 800, "height": 700, "deviceScaleFactor": 1, "mobile": False})
        cls.cross_url = f"http://127.0.0.1:{cls.cross.server_address[1]}/nocors.png"
        await cdp.send("Page.navigate", {"url": f"http://127.0.0.1:{cls.main.server_address[1]}/fixture.html?xp={cls.cross.server_address[1]}&xo=/nocors.png"})
        for _ in range(80):
            await asyncio.sleep(0.25)
            res = await cdp.send("Runtime.evaluate", {"expression": "window.fixtureReady&&fixtureReady()", "returnByValue": True})
            if res["result"].get("value"):
                return
        raise unittest.SkipTest("fixture page did not become ready")

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        cls.proc.wait(timeout=15)
        stop_servers(cls.main, cls.cross)
        shutil.rmtree(cls.profile, ignore_errors=True)

    def setUp(self):
        self.ws = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.ws, True)
        self.obs, _ = S.add_observation(self.ws, {"kind": "element", "message": "xo image", "selector": "#xo", "page_path": "/fixture.html"})

    def _assert_solid_image(self, path):
        w, h, rows = decode_gray(path.read_bytes())
        mean = sum(sum(r) for r in rows) / float(w * h)
        self.assertLess(abs(mean - SOLID_GRAY), TOLERANCE, mean)
        return w, h

    def test_tier4_clip_captures_cross_origin_image_without_cors(self):
        shot = CC.capture_observation(self.ws, self.obs["id"], debug_port=self.port)
        self.assertEqual((shot["tier"], shot["rect"]["w"], shot["rect"]["h"]), (4, 320, 180))
        self.assertEqual(self._assert_solid_image(self.ws / shot["path"]), (320, 180))
        self.assertEqual(S.load_catalog(self.ws)["observations"][0]["screenshots"][0]["tier"], 4)

    def test_tier4_unknown_selector_and_page_report_clearly(self):
        S.add_observation(self.ws, {"kind": "element", "message": "gone", "selector": "#nope", "page_path": "/fixture.html"})
        with self.assertRaisesRegex(CC.CaptureError, "matches nothing"):
            CC.capture_observation(self.ws, "OBS-002", debug_port=self.port)
        other, _ = S.add_observation(self.ws, {"kind": "element", "message": "elsewhere", "selector": "#xo", "page_path": "/other"})
        with self.assertRaisesRegex(CC.CaptureError, "no open tab"):
            CC.capture_observation(self.ws, other["id"], debug_port=self.port)

    def test_tier3_sidecar_fetches_the_same_image_when_target_is_allowed(self):
        original = F._is_public
        F._is_public = lambda ip: True  # the local fixture server is loopback; the real guard is tested elsewhere
        self.addCleanup(setattr, F, "_is_public", original)
        shot = SS.attach(self.ws, self.obs["id"], {"fetch_url": self.cross_url})
        self.assertEqual((shot["tier"], shot["path"].rsplit(".", 1)[1]), (3, "png"))
        self._assert_solid_image(self.ws / shot["path"])

    def test_tier3_refuses_the_loopback_fixture_by_default(self):
        with self.assertRaises(SS.UploadError) as ctx:
            SS.attach(self.ws, self.obs["id"], {"fetch_url": self.cross_url})
        self.assertEqual((ctx.exception.status, ctx.exception.code), (403, "forbidden_target"))

    def test_no_debug_port_message_is_actionable(self):
        with self.assertRaisesRegex(CC.CaptureError, "debug port"):
            CC.browser_ws_url(1)  # port 1 never answers


class CdpCaptureHud(CdpCaptureE2E):
    """HUD hiding and the `--full` fallback; inherits the Chrome fixture (and its tests, which are cheap to re-run)."""

    def _page_eval(self, expression):
        async def run(cdp):
            res = await cdp.send("Runtime.evaluate", {"expression": expression, "returnByValue": True})
            return res["result"].get("value")
        return run_on_page(self.port, run)

    def test_tier4_hides_the_hud_during_capture_and_restores_it(self):
        self._page_eval("(() => { const h = document.createElement('div'); h.id = '__frontier_hud__';"
                        " h.style.cssText = 'position:fixed;left:0;top:0;width:100vw;height:100vh;background:#f00;z-index:2147483647';"
                        " document.body.appendChild(h); return true; })()")
        self.addCleanup(self._page_eval, "(() => { const h = document.getElementById('__frontier_hud__'); if (h) h.remove(); })()")
        shot = CC.capture_observation(self.ws, self.obs["id"], debug_port=self.port)
        self._assert_solid_image(self.ws / shot["path"])  # a red overlay in the clip would fail the gray check
        self.assertEqual(self._page_eval("document.getElementById('__frontier_hud__').style.display"), "")

    def test_tier4_full_flag_captures_the_page_when_the_selector_matches_nothing(self):
        S.add_observation(self.ws, {"kind": "element", "message": "gone", "selector": "#nope", "page_path": "/fixture.html"})
        shot = CC.capture_observation(self.ws, "OBS-002", debug_port=self.port, full=True)
        self.assertEqual(shot["tier"], 4)
        self.assertGreater(shot["size"]["w"], 0)


class _FakeCdp:
    """Records `send` calls; `Runtime.evaluate` answers by what the expression does (HUD toggle vs clip measure)."""

    def __init__(self, box=None, fail_capture=False):
        self.calls, self.box, self.fail_capture = [], box, fail_capture

    async def send(self, method, params=None, session_id=None, timeout=None):
        expr = (params or {}).get("expression", "")
        kind = ("hud-hide" if "'important'" in expr else "hud-restore") if "__frontier_hud__" in expr else "measure" if "getBoundingClientRect" in expr else method
        self.calls.append(kind)
        if kind.startswith("hud"):
            return {"result": {"value": 2}}
        if kind == "measure":
            return {"result": {"value": self.box}}
        if self.fail_capture:
            raise RuntimeError("boom")
        return {"data": "iVBORw0KGgo="}


class HudHiddenAroundCapture(unittest.TestCase):
    BOX = {"x": 1, "y": 2, "w": 30, "h": 20, "dpr": 1, "tag": "img"}

    def _run(self, cdp, selector="#xo"):
        return asyncio.run(CC._clip_capture(cdp, "sid", selector))

    def test_hud_is_hidden_before_and_restored_after_the_capture(self):
        cdp = _FakeCdp(self.BOX)
        _, box = self._run(cdp)
        self.assertEqual(cdp.calls, ["hud-hide", "measure", "Page.captureScreenshot", "hud-restore"])
        self.assertEqual(box["hud_hidden"], 2)

    def test_hud_is_restored_when_the_selector_matches_nothing(self):
        cdp = _FakeCdp(None)
        with self.assertRaisesRegex(CC.CaptureError, "matches nothing.*--full"):
            self._run(cdp)
        self.assertEqual(cdp.calls, ["hud-hide", "measure", "hud-restore"])

    def test_hud_is_restored_when_the_screenshot_fails(self):
        cdp = _FakeCdp(self.BOX, fail_capture=True)
        with self.assertRaises(RuntimeError):
            self._run(cdp)
        self.assertEqual(cdp.calls[-1], "hud-restore")

    def test_hide_keeps_the_first_remembered_display_and_restore_applies_it(self):
        self.assertIn("hasAttribute", CC._hud_js(True))
        self.assertIn("getAttribute", CC._hud_js(False))

    def test_no_port_message_explains_inspect_toggle_is_not_a_port(self):
        self.assertIn("edge://inspect", CC.NO_PORT_MESSAGE)
        self.assertIn("--debug-port needs a browser started with a debug port", CC.NO_PORT_MESSAGE)


class _TabsCdp:
    def __init__(self, urls):
        self.infos = [{"type": "page", "targetId": f"T{i}", "url": u} for i, u in enumerate(urls)]
        self.infos.append({"type": "service_worker", "targetId": "SW", "url": "https://h/app/courses/_1_1/outline"})

    async def send(self, method, params=None, session_id=None, timeout=None):
        return {"targetInfos": self.infos}


class ClosestTabNamed(unittest.TestCase):
    OPEN = ["https://h/app/stream", "https://h/app/courses/_1_1/grades?x=1", "https://other/docs"]

    def _pick(self, urls, entry, url=None):
        return asyncio.run(CC._pick_tab(_TabsCdp(urls), entry, url))

    def test_exact_path_match_still_wins(self):
        self.assertEqual(self._pick(self.OPEN, {"page_path": "/app/stream/"}), "T0")

    def test_no_match_names_the_closest_tab_and_does_not_capture_it(self):
        with self.assertRaises(CC.CaptureError) as ctx:
            self._pick(self.OPEN, {"page_path": "/app/courses/_1_1/outline"})
        msg = str(ctx.exception)
        self.assertIn("no open tab matches page /app/courses/_1_1/outline", msg)
        self.assertIn("closest open tab is https://h/app/courses/_1_1/grades?x=1 (not captured)", msg)
        self.assertIn("pass --url 'https://h/app/courses/_1_1/grades?x=1'", msg)

    def test_explicit_url_miss_names_the_closest_tab_by_its_path(self):
        with self.assertRaisesRegex(CC.CaptureError, r"closest open tab is https://h/app/stream "):
            self._pick(self.OPEN, {}, url="https://elsewhere/app/stream/new")

    def test_no_shared_segment_means_no_hint(self):
        with self.assertRaises(CC.CaptureError) as ctx:
            self._pick(self.OPEN, {"page_path": "/admin/settings"})
        self.assertNotIn("closest", str(ctx.exception))

    def test_unknown_page_and_no_tabs_keep_the_plain_message(self):
        with self.assertRaisesRegex(CC.CaptureError, r"page \(unknown\); open it"):
            self._pick([], {})
        self.assertIsNone(CC.closest_tab_url([], "/app"))


class TabOfTheSite(unittest.TestCase):
    """OBS-054: two tabs on the same path, the entry's site decides."""
    TABS = ["https://b.example.test/app", "https://A.example.test:443/app?x=1"]

    def _pick(self, urls, entry, url=None):
        return asyncio.run(CC._pick_tab(_TabsCdp(urls), entry, url))

    def test_the_tab_of_the_known_site_is_taken(self):
        self.assertEqual(self._pick(self.TABS, {"page_path": "/app", "site": "https://a.example.test"}), "T1")

    def test_an_unknown_site_takes_the_first_tab_on_the_path(self):
        for entry in ({"page_path": "/app"}, {"page_path": "/app", "site": ""}):
            self.assertEqual(self._pick(self.TABS, entry), "T0")

    def test_only_another_site_open_is_refused_and_named(self):
        with self.assertRaises(CC.CaptureError) as ctx:
            self._pick(self.TABS[:1], {"page_path": "/app", "site": "https://a.example.test"})
        self.assertIn("no open tab matches page https://a.example.test/app; closest open tab is https://b.example.test/app", str(ctx.exception))

    def test_an_explicit_url_wins_over_the_site(self):
        entry = {"page_path": "/app", "site": "https://a.example.test"}
        self.assertEqual(self._pick(self.TABS, entry, url="https://b.example.test/app"), "T0")


if __name__ == "__main__":
    unittest.main()
