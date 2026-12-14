#!/usr/bin/env python3
"""`POST /observations/{id}/screenshot`: PNG validation, caps, gating, store round-trip and CLI listing."""

import base64
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import observation_cli as C
import observation_routes as R
import observation_screenshots as SS
import observation_store as S

PNG = SS.PNG_MAGIC + b"\x00" * 32
JSON_H = {"Content-Type": "application/json"}
ENV = {R.ENABLE_ENV: "1"}


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


class TestScreenshotRoute(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self.tmp.name).resolve()
        self.addCleanup(self.tmp.cleanup)
        self.obs, _ = S.add_observation(self.ws, {"kind": "element", "message": "shot me", "selector": "div.a"})

    def post(self, body, oid=None, headers=JSON_H, host="127.0.0.1", env=ENV):
        raw = body if isinstance(body, bytes) else json.dumps(body).encode()
        st, hdrs, out = R.handle("POST", f"/observations/{oid or self.obs['id']}/screenshot", "", headers, host, raw, self.ws, env)
        return st, json.loads(out), hdrs

    def test_valid_png_is_written_and_summarised(self):
        st, res, hdrs = self.post({"png": b64(PNG), "tier": 2, "size": {"w": 10, "h": 20}, "dpr": 2, "failures": ["tier1: tainted"]})
        self.assertEqual(st, 201)
        self.assertEqual(hdrs["X-Diagnostics-Contract"], "1")
        self.assertEqual((res["n"], res["tier"], res["dpr"], res["size"]), (1, 2, 2, {"w": 10, "h": 20}))
        self.assertEqual(res["path"], f".diagnostics/screenshots/{self.obs['id']}-1.png")
        self.assertEqual((self.ws / res["path"]).read_bytes(), PNG)
        self.assertNotIn("png", res)
        entry = S.get_observation(self.ws, self.obs["id"])
        self.assertEqual(entry["screenshots"][0]["failures"], ["tier1: tainted"])

    def test_data_url_and_fingerprint_addressing(self):
        st, res, _ = self.post({"png": "data:image/png;base64," + b64(PNG), "tier": 1}, oid=self.obs["fingerprint"])
        self.assertEqual(st, 201)
        self.assertTrue((self.ws / res["path"]).exists())

    def test_placeholder_without_png_writes_no_file(self):
        st, res, _ = self.post({"tier": 5, "failures": ["tier1: SecurityError"], "capture_failed": "tainted"})
        self.assertEqual((st, res["path"], res["tier"]), (201, None, 5))
        self.assertEqual(res["capture_failed"], "tainted")
        self.assertFalse((self.ws / ".diagnostics" / "screenshots").exists())

    def test_non_png_is_415_and_nothing_written(self):
        st, res, _ = self.post({"png": b64(b"GIF89a" + b"\x00" * 20), "tier": 1})
        self.assertEqual((st, res["error"]), (415, "unsupported_media_type"))
        self.assertEqual(self.post(b"x", headers={"Content-Type": "text/plain"})[0], 415)
        self.assertFalse(list((self.ws / ".diagnostics").glob("screenshots/*")))
        self.assertNotIn("screenshots", S.get_observation(self.ws, self.obs["id"]))

    def test_oversize_png_and_body_are_413(self):
        big = SS.PNG_MAGIC + b"\x00" * SS.MAX_PNG_BYTES
        self.assertEqual(self.post({"png": b64(big)})[0], 413)
        self.assertEqual(self.post(b"{" + b" " * SS.MAX_BODY_BYTES + b"}")[0], 413)
        self.assertFalse(list((self.ws / ".diagnostics").glob("screenshots/*")))

    def test_bad_json_and_bad_base64_are_400(self):
        self.assertEqual(self.post(b"{bad")[1]["error"], "invalid_json")
        self.assertEqual(self.post({"png": "***not base64***"})[1]["error"], "invalid_record")
        self.assertEqual(self.post([1, 2])[1]["error"], "invalid_record")

    def test_gate_loopback_and_unknown_id(self):
        self.assertEqual(self.post({"tier": 5}, env={})[0], 404)
        self.assertEqual(self.post({"tier": 5}, host="8.8.8.8")[0], 403)
        self.assertEqual(self.post({"tier": 5}, oid="OBS-999")[0], 404)

    def test_numbering_and_cap_drop_oldest_file(self):
        paths = [self.post({"png": b64(PNG), "tier": 1})[1]["path"] for _ in range(SS.MAX_SCREENSHOTS + 2)]
        shots = S.get_observation(self.ws, self.obs["id"])["screenshots"]
        self.assertEqual([s["n"] for s in shots], [3, 4, 5, 6, 7])
        self.assertFalse((self.ws / paths[0]).exists())
        self.assertTrue((self.ws / paths[-1]).exists())

    def test_v1_readers_unaffected_and_export_carries_summary(self):
        self.post({"png": b64(PNG), "tier": 1})
        st, _, body = R.handle("GET", "/observations", "", {}, "127.0.0.1", b"", self.ws, ENV)
        self.assertEqual(st, 200)
        bundle = S.export_observations(self.ws)
        self.assertEqual(bundle["observations"][0]["screenshots"][0]["tier"], 1)

    def test_cli_show_lists_screenshot_paths(self):
        res = self.post({"png": b64(PNG), "tier": 2})[1]
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            C._show_one(self.ws, S.get_observation(self.ws, self.obs["id"]), False)
        self.assertIn(f"screenshot: {res['path']} tier=2", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
