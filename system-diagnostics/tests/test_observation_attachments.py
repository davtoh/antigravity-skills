#!/usr/bin/env python3
"""Tests for OBS-179-1 Milestone 2: generic file attachments, /attachment route gating, and CLI show output."""

import base64
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import observation_attachments as ATT  # noqa: E402
import observation_cli  # noqa: E402
import observation_routes as R  # noqa: E402
import observation_store as S  # noqa: E402

JSON_H = {"Content-Type": "application/json"}
ENV = {R.ENABLE_ENV: "1"}


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


class TestGenericAttachmentsBackendAndCli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self.tmp.name).resolve()
        self.addCleanup(self.tmp.cleanup)
        self.obs, _ = S.add_observation(self.ws, {"kind": "note", "message": "generic attach"})

    def post(self, body, oid=None):
        raw = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
        st, _, out = R.handle("POST", f"/observations/{oid or self.obs['id']}/attachment", "", JSON_H, "127.0.0.1", raw, self.ws, ENV)
        return st, json.loads(out)

    def test_upload_read_delete_allowlisted_docs(self):
        samples = (
            ("app.log", b"ERR timeout\n", "text/plain"),
            ("notes.txt", b"hello world", "text/plain"),
            ("payload.json", b'{"ok":true}', "application/json"),
            ("metrics.csv", b"a,b\n1,2\n", "text/csv"),
        )
        for idx, (fname, data, mime) in enumerate(samples, start=1):
            with self.subTest(fname):
                st, res = self.post({"filename": fname, "data_url": f"data:{mime};base64,{b64(data)}"})
                self.assertEqual((st, res["filename"], res["type"], res["bytes"]), (201, fname, mime, len(data)))
                self.assertTrue(res["path"].startswith(".diagnostics/attachments/OBS-"))
                gst, _, gb = R.handle("GET", f"/observations/{self.obs['id']}/attachment/{idx}", "", {}, "127.0.0.1", b"", self.ws, ENV)
                got = json.loads(gb)
                self.assertEqual((gst, base64.b64decode(got["data"]), got["type"]), (200, data, mime))
                self.assertTrue(Path(got["file"]).is_file())
        buf = StringIO()
        with redirect_stdout(buf):
            observation_cli._show_one(self.ws, S.get_observation(self.ws, self.obs["id"]), full=False)
        out = buf.getvalue()
        for fname in ("app.log", "notes.txt", "payload.json", "metrics.csv"):
            self.assertIn("attachment: .diagnostics/attachments/", out)
            self.assertIn(f"filename={fname}", out)
        dst, _, db = R.handle("DELETE", f"/observations/{self.obs['id']}/attachment/1", "", {}, "127.0.0.1", b"", self.ws, ENV)
        self.assertEqual((dst, json.loads(db)["deleted"]), (200, True))
        self.assertEqual(R.handle("GET", f"/observations/{self.obs['id']}/attachment/1", "", {}, "127.0.0.1", b"", self.ws, ENV)[0], 404)

    def test_rejects_disallowed_extensions_oversize_and_fake_image(self):
        for bad in ("run.exe", "setup.sh", "page.html", "icon.svg", "noext"):
            st, res = self.post({"filename": bad, "data": b64(b"data")})
            self.assertEqual((st, res["error"]), (415, "unsupported_media_type"), bad)
        self.assertEqual(self.post({"filename": "fake.png", "data": b64(b"<svg></svg>")})[0], 415)
        self.assertEqual(self.post({"filename": "huge.log", "data": b64(b"x" * (ATT.MAX_FILE_BYTES + 1))})[0], 413)
        self.assertEqual(self.post(b"{" + b" " * ATT.MAX_BODY_BYTES + b"}")[0], 413)

    def test_traversal_filename_sanitized_and_containment_checked(self):
        st, res = self.post({"filename": "../../evil.log", "data": b64(b"safe")})
        self.assertEqual((st, res["filename"]), (201, "evil.log"))
        self.assertIsNotNone(ATT._inside_attachments(self.ws, res["path"]))
        self.assertIsNone(ATT._inside_attachments(self.ws, "../outside.log"))
        self.assertIsNone(ATT._inside_attachments(self.ws, ".diagnostics/observation_token"))
        cat = S.load_catalog(self.ws)
        cat["observations"][0]["attachments"][0]["path"] = "../outside.log"
        S.save_catalog(self.ws, cat)
        self.assertEqual(R.handle("GET", f"/observations/{self.obs['id']}/attachment/1", "", {}, "127.0.0.1", b"", self.ws, ENV)[0], 404)

    def test_attachment_route_gating_and_list_fields(self):
        self.assertIn("attachments", R.LIST_FIELDS)
        oid = self.obs["id"]
        self.assertEqual(R.handle("POST", f"/observations/{oid}/attachment", "", JSON_H, "8.8.8.8", b"{}", self.ws, ENV)[0], 403)
        self.assertEqual(R.handle("POST", f"/observations/{oid}/attachment", "", {"Content-Type": "text/plain"}, "127.0.0.1", b"{}", self.ws, ENV)[0], 415)
        self.assertEqual(R.handle("POST", f"/observations/{oid}/attachment", "", JSON_H, "127.0.0.1", b" " * (ATT.MAX_BODY_BYTES + 1), self.ws, ENV)[0], 413)
        env_tok = {**ENV, "FRONTIER_OBS_REQUIRE_TOKEN": "1"}
        self.assertEqual(R.handle("POST", f"/observations/{oid}/attachment", "", JSON_H, "127.0.0.1", b"{}", self.ws, env_tok)[0], 401)
        st, res = self.post({"filename": "app.log", "data": b64(b"hello")})
        self.assertEqual(st, 201)
        att_n = res["n"]
        listed = json.loads(R.handle("GET", "/observations", "", {}, "127.0.0.1", b"", self.ws, ENV)[2])["observations"][0]
        self.assertEqual(len(listed["attachments"]), 1)
        self.assertEqual(R.handle("GET", f"/observations/{oid}/attachment/{att_n}", "", {}, "8.8.8.8", b"", self.ws, ENV)[0], 403)
        self.assertEqual(R.handle("DELETE", f"/observations/{oid}/attachment/{att_n}", "", {}, "127.0.0.1", b"", self.ws, env_tok)[0], 401)
        gst, ghdr, gbody = R.handle("GET", f"/observations/{oid}/attachment/{att_n}", "", {}, "127.0.0.1", b"", self.ws, ENV)
        self.assertEqual((gst, ghdr.get("Cache-Control"), json.loads(gbody)["type"]), (200, "no-store", "text/plain"))


if __name__ == "__main__":
    unittest.main()
