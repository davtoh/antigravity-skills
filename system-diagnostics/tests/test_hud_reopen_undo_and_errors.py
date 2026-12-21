#!/usr/bin/env python3
"""Unit tests for Milestone 1: HUD reopen/undo lifecycle, follow-ups, CSRF header, error surfacing & .venv resolution."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import venv

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
import observation_assets  # noqa: E402
import observation_routes as R  # noqa: E402
import observation_store as S  # noqa: E402

ENV_ON = {"FRONTIER_DEBUG_OBSERVATIONS": "1"}
JSON_H = {"Content-Type": "application/json"}
LOCAL = "127.0.0.1"
HUD_DRIVER = ROOT / "tests" / "fixtures" / "hud" / "ux_reopen_undo_driver.js"


class TestStoreUndoAndFollowUps(unittest.TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.ws = Path(self._td.name).resolve()

    def _call(self, method: str, path: str, body: dict | None = None):
        raw = json.dumps(body).encode("utf-8") if body is not None else b""
        st, _, out = R.handle(method, path, "", JSON_H, LOCAL, raw, self.ws, ENV_ON)
        return st, json.loads(out) if out else {}

    def _seed_resolved(self, msg: str = "original crash description") -> str:
        _, created = self._call("POST", "/observation", {"kind": "error", "message": msg})
        oid = created["id"]
        S.update_status(
            self.ws, oid, "resolved", note="done", resolution="fixed guard",
            linked_commit="abc1234", resolved_plan="plan_a", resolved_milestone="M1",
        )
        return oid

    def test_undo_reopen_requires_flag_and_prior_resolution(self) -> None:
        _, fresh = self._call("POST", "/observation", {"kind": "note", "message": "brand new"})
        fid = fresh["id"]
        self.assertEqual(self._call("PATCH", f"/observations/{fid}", {"status": "confirmed", "undo_reopen": True})[0], 400)
        self.assertEqual(self._call("PATCH", f"/observations/{fid}", {"status": "confirmed", "undo_reopen": "yes"})[0], 400)

        oid = self._seed_resolved()
        self.assertEqual(self._call("PATCH", f"/observations/{oid}", {"status": "confirmed"})[0], 200)
        self.assertEqual(self._call("PATCH", f"/observations/{oid}", {"status": "open"})[0], 200)
        self.assertEqual(self._call("PATCH", f"/observations/{oid}", {"status": "confirmed"})[0], 400)
        st, undone = self._call("PATCH", f"/observations/{oid}", {"status": "confirmed", "undo_reopen": True})
        self.assertEqual((st, undone["status"], undone["history"][-1]["note"]), (200, "confirmed", "undo_reopen"))

        st2, back = self._call("PATCH", f"/observations/{oid}", {"status": "resolved", "undo_reopen": True})
        self.assertEqual((st2, back["status"]), (200, "resolved"))

    def test_reopen_and_followups_preserve_original_message(self) -> None:
        oid = self._seed_resolved("initial button overlap")
        st, reopened = self._call("PATCH", f"/observations/{oid}", {"status": "open", "followup": "still clips at 1280px"})
        self.assertEqual((st, reopened["original_message"], reopened["message"]), (200, "initial button overlap", "initial button overlap"))
        self.assertEqual(len(reopened["followups"]), 1)
        self.assertEqual((reopened["followups"][0]["note"], reopened["followups"][0]["status_from"], reopened["followups"][0]["status_to"]), ("still clips at 1280px", "resolved", "open"))

        st2, patched = self._call(
            "PATCH", f"/observations/{oid}",
            {"message": "rewritten summary", "add_followup": {"note": "verified on resize", "author": "qa"}},
        )
        self.assertEqual((st2, patched["original_message"], patched["message"]), (200, "initial button overlap", "rewritten summary"))
        self.assertEqual([f["note"] for f in patched["followups"]], ["still clips at 1280px", "verified on resize"])
        self.assertEqual(patched["followups"][1]["author"], "qa")

        self.assertEqual(self._call("PATCH", f"/observations/{oid}", {"followup": "   "})[0], 400)
        self.assertEqual(self._call("PATCH", f"/observations/{oid}", {"followup": 123})[0], 400)
        self.assertEqual(self._call("PATCH", f"/observations/{oid}", {"followup": {"note": 9}})[0], 400)

        listed = self._call("GET", "/observations")[1]["observations"][0]
        self.assertEqual(listed["original_message"], "initial button overlap")
        self.assertEqual(len(listed["followups"]), 2)
        self.assertEqual((listed["resolution"], listed["linked_commit"]), ("fixed guard", "abc1234"))


@unittest.skipUnless(shutil.which("node"), "Node.js required")
class TestHudCsrfErrorsUndoAndFollowUps(unittest.TestCase):
    def test_hud_header_error_surfacing_undo_and_render(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            bundle_path = Path(td) / "bundle.js"
            bundle_path.write_text(observation_assets.hud_bundle(), encoding="utf-8")
            proc = subprocess.run(
                ["node", str(HUD_DRIVER), str(bundle_path)],
                capture_output=True, text=True, encoding="utf-8", timeout=30,
            )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout)

        self.assertTrue(all(h == "hud" for h in out["initHeaders"]))
        self.assertEqual(out["methodHeaders"], [["POST", "hud"], ["GET", "hud"], ["PATCH", "hud"], ["DELETE", "hud"]])

        self.assertIn("Confirm failed (500): db down", out["confirmFail"]["text"])
        self.assertIsNone(out["confirmFail"]["undo"])
        self.assertIn("Reopen failed (403): denied", out["reopenFail"]["text"])
        self.assertIsNone(out["reopenFail"]["undo"])
        self.assertIn("Dismiss failed (500): err", out["dismissFail"]["text"])
        self.assertIsNone(out["dismissFail"]["undo"])
        self.assertIn("Confirm failed (?): offline", out["confirmReject"])

        self.assertIn('data-da="undo"', out["confirmOk"]["html"])
        self.assertEqual(out["undoConfirm"]["body"], {"status": "resolved", "undo_reopen": True})
        self.assertIn("Restored resolved", out["undoConfirm"]["text"])

        self.assertIn('data-da="undo"', out["reopenOk"]["html"])
        self.assertIn("Undo failed (400): cannot undo", out["undoFail"]["text"])
        self.assertEqual(out["undoFail"]["undoKept"]["id"], "OBS-001")
        self.assertEqual(out["undoReopenOk"]["body"], {"status": "resolved", "undo_reopen": True})

        self.assertEqual(out["emptyFollowup"], {"text": "Enter a follow-up note first", "reqs": 0})
        self.assertEqual(out["reopenFollowupOk"]["body"], {"status": "open", "followup": "still flickers"})
        self.assertIn('data-da="undo"', out["reopenFollowupOk"]["html"])

        for marker in ('data-da="reopen-followup"', 'data-da="followup-note"'):
            self.assertIn(marker, out["resolvedHtml"])
        for marker in ('data-da="prior-resolution"', 'data-da="prov-plan"', 'data-da="prov-commit"', 'data-da="original-message"', "orig bug", "first check", 'data-da="add-followup"'):
            self.assertIn(marker, out["reopenedHtml"])


class TestLauncherVenvResolution(unittest.TestCase):
    def test_py_sh_prefers_cwd_venv_and_is_lf_only(self) -> None:
        raw = (SCRIPTS / "py.sh").read_bytes()
        self.assertNotIn(b"\r\n", raw)
        text = raw.decode("utf-8")
        self.assertIn('"$PWD/.venv/bin/python"', text)
        self.assertLess(text.index("$PWD/.venv/bin/python"), text.index("$VIRTUAL_ENV/bin/python"))

    def test_py_cmd_prefers_cwd_venv(self) -> None:
        text = (SCRIPTS / "py.cmd").read_text(encoding="utf-8")
        self.assertIn(r"%CD%\.venv\Scripts\python.exe", text)
        self.assertLess(text.index("%CWD_VENV%"), text.index("%VIRTUAL_ENV%"))

    @unittest.skipUnless(os.name == "nt", "Windows cmd.exe launcher test")
    def test_py_cmd_executes_cwd_venv_python(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td).resolve()
            venv_dir = ws / ".venv"
            venv.EnvBuilder(with_pip=False).create(venv_dir)
            probe = ws / "print_exe.py"
            probe.write_text("import sys; print(sys.executable)\n", encoding="utf-8")
            env = {k: v for k, v in os.environ.items() if k.upper() != "VIRTUAL_ENV"}
            proc = subprocess.run(
                ["cmd.exe", "/c", str(SCRIPTS / "py.cmd"), str(probe)],
                cwd=ws, env=env, capture_output=True, text=True, encoding="utf-8", timeout=30,
            )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        resolved = Path(proc.stdout.strip()).resolve()
        self.assertEqual(resolved, (venv_dir / "Scripts" / "python.exe").resolve())


if __name__ == "__main__":
    unittest.main()
