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
import observation_token

PNG = SS.PNG_MAGIC + b"\x00" * 32
JSON_H = {"Content-Type": "application/json"}
ENV = {R.ENABLE_ENV: "1"}


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


class _ShotCase(unittest.TestCase):
    """Shared fixture: a temp workspace with one observation, and a `post` helper for the upload route."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self.tmp.name).resolve()
        self.addCleanup(self.tmp.cleanup)
        self.obs, _ = S.add_observation(self.ws, {"kind": "element", "message": "shot me", "selector": "div.a"})

    def post(self, body, oid=None, headers=JSON_H, host="127.0.0.1", env=ENV):
        raw = body if isinstance(body, bytes) else json.dumps(body).encode()
        st, hdrs, out = R.handle("POST", f"/observations/{oid or self.obs['id']}/screenshot", "", headers, host, raw, self.ws, env)
        return st, json.loads(out), hdrs


class TestScreenshotRoute(_ShotCase):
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

    def test_non_image_is_415_and_nothing_written(self):
        for raw in (b"not an image" + b"\x00" * 20, b"<svg xmlns='http://www.w3.org/2000/svg'></svg>"):
            st, res, _ = self.post({"png": b64(raw), "tier": 1})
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

    def test_no_evict_refuses_at_the_cap_and_keeps_every_shot(self):
        for _ in range(SS.MAX_SCREENSHOTS - 1):
            self.post({"png": b64(PNG), "tier": 1})
        self.assertEqual(self.post({"png": b64(PNG), "tier": 1, "no_evict": True})[0], 201)  # the fifth still fits
        st, body = self.post({"png": b64(PNG), "tier": 1, "no_evict": True})[:2]
        self.assertEqual((st, body["error"]), (409, "shot_cap"))
        shots = S.get_observation(self.ws, self.obs["id"])["screenshots"]
        self.assertEqual([s["n"] for s in shots], [1, 2, 3, 4, 5])
        self.assertTrue(all((self.ws / s["path"]).exists() for s in shots))

    def test_selector_round_trips_capped_and_optional(self):
        """OBS-032: the shot keeps the selector it was taken from; old shots (none sent) load without one."""
        self.post({"png": b64(PNG), "tier": 1, "selector": "  #save-button  "})
        self.post({"png": b64(PNG), "tier": 1, "selector": "x" * (SS.MAX_SELECTOR + 50)})
        self.post({"png": b64(PNG), "tier": 1})
        self.post({"tier": 5, "selector": 42})
        shots = S.get_observation(self.ws, self.obs["id"])["screenshots"]
        self.assertEqual(shots[0]["selector"], "#save-button")
        self.assertEqual(len(shots[1]["selector"]), SS.MAX_SELECTOR)
        self.assertNotIn("selector", shots[2])
        self.assertNotIn("selector", shots[3])
        st, _, body = R.handle("GET", f"/observations/{self.obs['id']}", "", {}, "127.0.0.1", b"", self.ws, ENV)
        self.assertEqual((st, json.loads(body)["screenshots"][0]["selector"]), (200, "#save-button"))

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


class TestScreenshotDelete(_ShotCase):
    """`DELETE /observations/{id}/screenshot/{n}`; reuses the route fixture and `post` helper."""

    def delete(self, n, oid=None, headers=JSON_H, host="127.0.0.1", env=ENV):
        st, _, out = R.handle("DELETE", f"/observations/{oid or self.obs['id']}/screenshot/{n}", "", headers, host, b"", self.ws, env)
        return st, json.loads(out)

    def test_delete_removes_entry_and_file_and_keeps_the_others(self):
        self.post({"png": b64(PNG)})
        _, second, _ = self.post({"png": b64(PNG + b"1")})
        st, res = self.delete(1)
        self.assertEqual((st, res), (200, {"deleted": True, "id": self.obs["id"], "n": 1}))
        self.assertFalse((self.ws / f".diagnostics/screenshots/{self.obs['id']}-1.png").exists())
        self.assertTrue((self.ws / second["path"]).exists())
        self.assertEqual([x["n"] for x in S.load_catalog(self.ws)["observations"][0]["screenshots"]], [2])

    def test_delete_placeholder_and_fingerprint_addressing(self):
        self.post({"tier": 5, "capture_failed": "no image"})
        st, res = self.delete(1, oid=self.obs["fingerprint"])
        self.assertEqual((st, res["n"]), (200, 1))
        self.assertEqual(S.load_catalog(self.ws)["observations"][0]["screenshots"], [])

    def test_delete_unknown_targets_are_404(self):
        self.post({"png": b64(PNG)})
        for n, oid in ((9, None), ("x", None), (1, "OBS-099")):
            st, res = self.delete(n, oid=oid)
            self.assertEqual((st, res["error"]), (404, "not_found"), (n, oid))
        self.assertEqual(len(S.load_catalog(self.ws)["observations"][0]["screenshots"]), 1)

    def test_delete_is_gated_and_loopback_only(self):
        self.post({"png": b64(PNG)})
        self.assertEqual(self.delete(1, env={})[0], 404)
        self.assertEqual(self.delete(1, host="10.0.0.5")[0], 403)
        self.assertEqual(len(S.load_catalog(self.ws)["observations"][0]["screenshots"]), 1)

    def test_delete_never_unlinks_a_file_outside_the_screenshot_folder(self):
        victim = self.ws / "keep.txt"
        victim.write_text("keep")
        _, res, _ = self.post({"png": b64(PNG)})
        cat = S.load_catalog(self.ws)
        cat["observations"][0]["screenshots"][0]["path"] = "keep.txt"
        S.save_catalog(self.ws, cat)
        self.assertEqual(self.delete(1)[0], 200)
        self.assertTrue(victim.exists())


class TestScreenshotRead(_ShotCase):
    """OBS-037: `GET /observations/{id}/screenshot/{n}` gives the HUD its previews back after a reload."""

    def read(self, n, oid=None, headers=None, host="127.0.0.1", env=ENV):
        st, hdrs, out = R.handle("GET", f"/observations/{oid or self.obs['id']}/screenshot/{n}", "", headers or {}, host, b"", self.ws, env)
        return st, json.loads(out), hdrs

    def repoint(self, path):
        cat = S.load_catalog(self.ws)
        cat["observations"][0]["screenshots"][0]["path"] = path
        S.save_catalog(self.ws, cat)

    def test_read_returns_the_stored_bytes_as_json(self):
        self.post({"png": b64(PNG + b"\x80\xff\r\n")})
        for oid in (None, self.obs["fingerprint"]):
            st, res, hdrs = self.read(1, oid=oid)
            self.assertEqual((st, res["id"], res["n"], res["type"]), (200, self.obs["id"], 1, "image/png"))
            self.assertEqual(base64.b64decode(res["data"], validate=True), PNG + b"\x80\xff\r\n")
            self.assertEqual((hdrs["Content-Type"], hdrs["Cache-Control"]), ("application/json", "no-store"))

    def test_file_is_the_absolute_path_and_only_in_this_answer(self):
        """OBS-049: Copy path needs it; it holds the user's folder names, so lists and exports must not carry it."""
        _, made, _ = self.post({"png": b64(PNG)})
        stored = (self.ws / made["path"]).resolve()
        self.assertEqual(self.read(1)[1]["file"], str(stored))
        for path in ("/observations", f"/observations/{self.obs['id']}"):
            body = R.handle("GET", path, "", {}, "127.0.0.1", b"", self.ws, ENV)[2]
            self.assertNotIn("file", json.loads(body).get("screenshots", [{}])[0], path)
            self.assertNotIn(json.dumps(str(stored)).encode(), body, path)
        self.assertNotIn("file", made)

    def test_type_follows_the_stored_extension(self):
        self.post({"png": b64(PNG)})
        folder = self.ws / ".diagnostics" / "screenshots"
        for ext, mime in (("jpg", "image/jpeg"), ("gif", "image/gif"), ("webp", "image/webp")):
            (folder / f"shot.{ext}").write_bytes(b"img")
            self.repoint(f".diagnostics/screenshots/shot.{ext}")
            self.assertEqual(self.read(1)[1].get("type"), mime)

    def test_placeholder_missing_file_and_unknown_targets_are_404(self):
        self.post({"tier": 5, "capture_failed": "no image"})
        _, gone, _ = self.post({"png": b64(PNG)})
        (self.ws / gone["path"]).unlink()
        for n, oid in ((1, None), (2, None), (9, None), ("x", None), ("\u00b2", None), (1, "OBS-099")):
            st, res, _ = self.read(n, oid=oid)
            self.assertEqual((st, res["error"]), (404, "not_found"), (n, oid))

    def test_never_reads_outside_the_screenshot_folder(self):
        self.post({"png": b64(PNG)})
        (self.ws / "secret.png").write_bytes(PNG)
        link = self.ws / ".diagnostics" / "screenshots" / "link.png"
        paths = ["secret.png", ".diagnostics/screenshots/../../secret.png", str(self.ws / "secret.png"), ".diagnostics/screenshots"]
        try:
            link.symlink_to(self.ws / "secret.png")
            paths.append(".diagnostics/screenshots/link.png")
        except OSError:
            pass  # Windows without the symlink privilege
        for path in paths:
            self.repoint(path)
            st, res, _ = self.read(1)
            self.assertEqual((st, "data" in res), (404, False), path)

    def test_only_image_files_are_read(self):
        self.post({"png": b64(PNG)})
        (self.ws / ".diagnostics" / "screenshots" / "notes.txt").write_text("x")
        self.repoint(".diagnostics/screenshots/notes.txt")
        self.assertEqual(self.read(1)[0], 404)

    def test_read_is_gated_loopback_only_and_needs_the_token(self):
        self.post({"png": b64(PNG)})
        self.assertEqual(self.read(1, env={})[0], 404)
        self.assertEqual(self.read(1, host="10.0.0.5")[0], 403)
        locked = {**ENV, "FRONTIER_OBS_REQUIRE_TOKEN": "1"}
        self.assertEqual(self.read(1, env=locked)[0], 401)
        token = observation_token.load_or_create(self.ws)
        self.assertEqual(self.read(1, env=locked, headers={observation_token.HEADER: token})[0], 200)


if __name__ == "__main__":
    unittest.main()
