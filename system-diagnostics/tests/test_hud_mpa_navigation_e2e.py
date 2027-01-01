#!/usr/bin/env python3
"""Chrome-gated headless E2E test for OBS-010 Milestone 2: MPA navigation continuity.

Starts Record + Perf on /page-a, opens the Observations drawer, performs a real full-page
navigation to /page-b, verifies seamless drawer/dialog reopen + continuation badge +
combined timeline across pages, stops & saves, then navigates to /page-c to confirm clean idle.
"""

import json
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
import observation_assets  # noqa: E402
from _cdp_page import stop_servers  # noqa: E402
from test_observation_hud_capture import _chrome_available  # noqa: E402
from test_observation_hud_feedback_dom import FeedbackProbe  # noqa: E402


def _page_html(title: str, btn_id: str, ping_path: str) -> bytes:
    return (
        f"<!doctype html><html><head><meta charset='utf-8'><title>{title}</title></head>"
        f"<body><button id='{btn_id}' onclick=\"fetch('{ping_path}')\">{title}</button>"
        "<script>window.__FRONTIER_DEBUG__ = true;</script>"
        "<script src='/api/diagnostics/hud.js'></script></body></html>"
    ).encode("utf-8")


class _MpaHandler(BaseHTTPRequestHandler):
    posts: list[dict] = []

    def log_message(self, *args):
        pass

    def _send(self, code: int, body: bytes, ctype: str):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/api/diagnostics/hud.js":
            return self._send(200, observation_assets.hud_bundle().encode("utf-8"), "application/javascript")
        if path == "/api/diagnostics/observations":
            return self._send(200, b'{"observations":[],"total":0}', "application/json")
        if path == "/api/diagnostics/perf":
            return self._send(200, b'{"cpu_pct":15}', "application/json")
        if path.startswith("/api/ping-"):
            return self._send(200, b'{"ok":true}', "application/json")
        if path == "/page-a":
            return self._send(200, _page_html("Page A", "btn-a", "/api/ping-a"), "text/html")
        if path == "/page-b":
            return self._send(200, _page_html("Page B", "btn-b", "/api/ping-b"), "text/html")
        if path == "/page-c":
            return self._send(200, _page_html("Page C", "btn-c", "/api/ping-c"), "text/html")
        return self._send(404, b"not found", "text/plain")

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        body = json.loads(raw) if raw else {}
        type(self).posts.append(body)
        return self._send(201, b'{"id":"OBS-201"}', "application/json")


_PAGE_A_JS = """(async () => {
  const H = window.__FRONTIER_HUD__, q = s => H.panelEl.querySelector(s);
  const idle = {
    panelOpen: H.panelOpen,
    cardHidden: q('[data-a=card]').hidden,
    drawerHidden: H.drawerEl.hidden,
    contHidden: q('[data-a=session-cont]').hidden,
  };
  q('[data-a=toggle]').click();
  const rid = H.record();
  q('[data-a=perf-toggle]').click();
  q('[data-a=drawer-quick]').click();
  document.getElementById('btn-a').click();
  await new Promise(r => setTimeout(r, 150));
  await H.sampleServerPerf();
  return { idle, rid, contHiddenOnA: q('[data-a=session-cont]').hidden, tlA: H.timeline.slice() };
})()"""

_PAGE_B_JS = """(async () => {
  const H = window.__FRONTIER_HUD__, q = s => H.panelEl.querySelector(s);
  const onLoad = {
    panelOpen: H.panelOpen,
    cardHidden: q('[data-a=card]').hidden,
    drawerOpen: H.drawerState.open,
    drawerHidden: H.drawerEl.hidden,
    recording: H.isRecording(),
    rid: H.recordingId,
    perfOn: H.perfEnabled(),
    perfBarHidden: q('[data-a=perf-bar]').hidden,
    contHidden: q('[data-a=session-cont]').hidden,
    contText: q('[data-a=session-cont]').textContent,
    dstatus: q('[data-a=dstatus]').textContent,
  };
  document.getElementById('btn-b').click();
  await new Promise(r => setTimeout(r, 150));
  const combined = H.timeline.slice();
  H.stop();
  const afterStopCont = {
    hidden: q('[data-a=session-cont]').hidden,
    text: q('[data-a=session-cont]').textContent,
  };
  q('[data-a=msg]').value = 'Cross-page trace OBS-010';
  await H.logObservation('note', 'Cross-page trace OBS-010');
  H.togglePerf(false);
  const afterPerfOffCont = {
    hidden: q('[data-a=session-cont]').hidden,
    text: q('[data-a=session-cont]').textContent,
  };
  H.toggleDrawer(false);
  q('[data-a=toggle]').click();
  return { onLoad, combined, afterStopCont, afterPerfOffCont };
})()"""

_PAGE_C_JS = """(() => {
  const H = window.__FRONTIER_HUD__, q = s => H.panelEl.querySelector(s);
  return {
    panelOpen: H.panelOpen,
    cardHidden: q('[data-a=card]').hidden,
    drawerOpen: H.drawerState.open,
    drawerHidden: H.drawerEl.hidden,
    recording: H.isRecording(),
    perfOn: H.perfEnabled(),
    contHidden: q('[data-a=session-cont]').hidden,
    storageKeys: Object.keys(sessionStorage),
  };
})()"""


class _MpaNavProbe(FeedbackProbe):
    @classmethod
    async def _wait_hud(cls):
        await cls._ev(
            "(async () => { for (let i = 0; i < 60 && !window.__FRONTIER_HUD__; i++)"
            " await new Promise(r => setTimeout(r, 50)); return !!window.__FRONTIER_HUD__; })()"
        )

    @classmethod
    async def _probe(cls, cdp):
        cls.cdp = cdp
        _MpaHandler.posts.clear()
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _MpaHandler)
        base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        try:
            await cls.cdp.send("Page.enable")
            await cls.cdp.send("Page.navigate", {"url": f"{base}/page-a"})
            await cls._wait_hud()
            page_a = await cls._ev(_PAGE_A_JS)

            await cls.cdp.send("Page.navigate", {"url": f"{base}/page-b"})
            await cls._wait_hud()
            await cls._ev("new Promise(r => setTimeout(r, 150))")
            page_b = await cls._ev(_PAGE_B_JS)

            await cls.cdp.send("Page.navigate", {"url": f"{base}/page-c"})
            await cls._wait_hud()
            page_c = await cls._ev(_PAGE_C_JS)
            return {"page_a": page_a, "page_b": page_b, "page_c": page_c, "posts": list(_MpaHandler.posts)}
        finally:
            stop_servers(cls.server)


@unittest.skipUnless(_chrome_available(), "Chrome/Chromium not available")
class HudMpaNavigationE2E(_MpaNavProbe, unittest.TestCase):
    def test_idle_start_on_page_a_no_flicker(self):
        self.assertEqual(
            self.out["page_a"]["idle"],
            {"panelOpen": False, "cardHidden": True, "drawerHidden": True, "contHidden": True},
        )
        self.assertTrue(self.out["page_a"]["contHiddenOnA"])

    def test_page_b_reopens_with_continuation_and_combined_timeline(self):
        rid = self.out["page_a"]["rid"]
        on_load = self.out["page_b"]["onLoad"]
        self.assertTrue(on_load["panelOpen"])
        self.assertFalse(on_load["cardHidden"])
        self.assertTrue(on_load["drawerOpen"])
        self.assertFalse(on_load["drawerHidden"])
        self.assertTrue(on_load["recording"])
        self.assertEqual(on_load["rid"], rid)
        self.assertTrue(on_load["perfOn"])
        self.assertFalse(on_load["perfBarHidden"])
        self.assertFalse(on_load["contHidden"])
        self.assertIn("Resumed from /page-a", on_load["contText"])
        self.assertIn(rid, on_load["contText"])
        self.assertIn("Perf", on_load["contText"])
        self.assertIn("Resumed from /page-a", on_load["dstatus"])

        types_targets = [(ev.get("type"), ev.get("target")) for ev in self.out["page_b"]["combined"]]
        self.assertIn(("click", "#btn-a"), types_targets)
        self.assertIn(("fetch", "/api/ping-a"), types_targets)
        self.assertIn(("nav", "/page-b"), types_targets)
        self.assertIn(("click", "#btn-b"), types_targets)
        self.assertIn(("fetch", "/api/ping-b"), types_targets)

    def test_stop_save_clears_indicator_and_posts_combined_trace(self):
        self.assertFalse(self.out["page_b"]["afterStopCont"]["hidden"])
        self.assertEqual(self.out["page_b"]["afterStopCont"]["text"], "Resumed from /page-a: Perf")
        self.assertEqual(self.out["page_b"]["afterPerfOffCont"], {"hidden": True, "text": ""})
        self.assertEqual(len(self.out["posts"]), 1)
        posted = self.out["posts"][0]
        self.assertEqual(posted["recording_id"], self.out["page_a"]["rid"])
        targets = [(ev.get("type"), ev.get("target")) for ev in posted.get("timeline", [])]
        self.assertIn(("click", "#btn-a"), targets)
        self.assertIn(("nav", "/page-b"), targets)
        self.assertIn(("click", "#btn-b"), targets)
        self.assertIn("perf_snapshot", posted)

    def test_page_c_loads_cleanly_idle(self):
        self.assertEqual(
            self.out["page_c"],
            {
                "panelOpen": False,
                "cardHidden": True,
                "drawerOpen": False,
                "drawerHidden": True,
                "recording": False,
                "perfOn": False,
                "contHidden": True,
                "storageKeys": [],
            },
        )


if __name__ == "__main__":
    unittest.main()
