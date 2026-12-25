#!/usr/bin/env python3
"""Tests for OBS-020 (trace chips + composer restore), OBS-021 (export/import), OBS-022 (collapsed dirty)."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import observation_assets  # noqa: E402
import observation_routes as R  # noqa: E402
import observation_store as S  # noqa: E402

ENV_ON = {"FRONTIER_DEBUG_OBSERVATIONS": "1"}
JSON_H = {"Content-Type": "application/json"}
LOCAL = "127.0.0.1"
UX_TRACE_DRIVER = ROOT / "tests" / "fixtures" / "hud" / "ux_trace_export_driver.js"
UX_CONTROLS_DRIVER = ROOT / "tests" / "fixtures" / "hud" / "ux_controls_driver.js"


class TestObservationTraceAndExportBackend(unittest.TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.ws = Path(self._td.name).resolve()

    def _call(self, method: str, path: str, query: str = "", headers: dict | None = None,
              host: str = LOCAL, body: bytes = b"", env: dict | None = None):
        return R.handle(method, path, query, headers or {}, host, body, self.ws, ENV_ON if env is None else env)

    def test_list_fields_include_trace_metadata_and_compact_timeline(self) -> None:
        timeline = [{"t": i * 10, "type": "click", "target": f"#b{i}", "extra": "ignored"} for i in range(12)]
        rec = {
            "kind": "idea", "page_path": "/#live", "selector": "#live-stream-img",
            "message": "trace attached", "recording_id": "rec-f6d540",
            "window": {"started_at": "2026-11-27T00:00:00Z", "stopped_at": "2026-11-27T00:00:05Z"},
            "timeline": timeline,
        }
        st, _, _ = self._call("POST", "/observation", headers=JSON_H, body=json.dumps(rec).encode("utf-8"))
        self.assertEqual(st, 201)
        listed = json.loads(self._call("GET", "/observations")[2])["observations"]
        row = listed[0]
        self.assertEqual(row["recording_id"], "rec-f6d540")
        self.assertEqual(row["window"]["started_at"], "2026-11-27T00:00:00Z")
        self.assertEqual(row["trace_count"], 12)
        self.assertEqual(len(row["timeline"]), 5)
        self.assertEqual(row["timeline"][-1], {"t": 110, "type": "click", "target": "#b11"})

    def test_export_redacts_secrets_and_filters_by_status_or_kind(self) -> None:
        self._call("POST", "/observation", headers=JSON_H, body=json.dumps({
            "kind": "note", "message": "one", "attrs": {"password": "pw", "id": "ok"}, "value": "secret",
        }).encode("utf-8"))
        self._call("POST", "/observation", headers=JSON_H, body=json.dumps({
            "kind": "idea", "message": "two",
        }).encode("utf-8"))
        self._call("PATCH", "/observations/OBS-001", headers=JSON_H, body=b'{"status":"dismissed"}')

        st, hdrs, body = self._call("GET", "/observations/export")
        self.assertEqual(st, 200)
        self.assertEqual(hdrs["X-Diagnostics-Contract"], "1")
        self.assertIn("observations-export.json", hdrs["Content-Disposition"])
        bundle = json.loads(body)
        self.assertEqual(bundle["count"], 2)
        dumped = json.dumps(bundle)
        self.assertNotIn("secret", dumped)
        self.assertNotIn('"password"', dumped)

        idea_only = json.loads(self._call("GET", "/observations/export", "kind=idea")[2])
        self.assertEqual(idea_only["count"], 1)
        self.assertEqual(idea_only["observations"][0]["kind"], "idea")
        self.assertEqual(self._call("GET", "/observations/export", "status=bogus")[0], 400)
        self.assertEqual(self._call("GET", "/observations/export", host="8.8.8.8")[0], 403)
        self.assertEqual(self._call("GET", "/observations/export", env={})[0], 404)

    def test_import_roundtrip_idempotent_update_and_new_workspace(self) -> None:
        self._call("POST", "/observation", headers=JSON_H, body=json.dumps({
            "kind": "element", "page_path": "/#studio", "selector": "#btn", "message": "initial",
        }).encode("utf-8"))
        bundle = json.loads(self._call("GET", "/observations/export")[2])

        same = self._call("POST", "/observations/import", headers=JSON_H, body=json.dumps(bundle).encode("utf-8"))
        self.assertEqual((same[0], json.loads(same[2])), (200, {"schema": 1, "imported": 0, "updated": 0, "skipped": 1, "dropped_links": [],
                         "projects": [{"name": "Unsorted", "imported": 0, "updated": 0, "skipped": 1}], "total": 1}))

        bundle["observations"][0]["message"] = "edited offline"
        bundle["observations"][0]["status"] = "triaged"
        bundle["observations"].append({"kind": "idea", "message": "added offline", "attrs": {"cookie": "bad", "tag": "div"}})
        edited = self._call("POST", "/observations/import", headers=JSON_H, body=json.dumps(bundle).encode("utf-8"))
        self.assertEqual((edited[0], json.loads(edited[2])), (200, {"schema": 1, "imported": 1, "updated": 1, "skipped": 0, "dropped_links": [],
                         "projects": [{"name": "Unsorted", "imported": 1, "updated": 1, "skipped": 0}], "total": 2}))

        obs1 = S.get_observation(self.ws, "OBS-001")
        obs2 = S.get_observation(self.ws, "OBS-002")
        self.assertEqual((obs1["message"], obs1["status"], obs1["history"][-1]["note"]), ("edited offline", "triaged", "imported"))
        self.assertEqual(obs2["attrs"], {"tag": "div"})

        with tempfile.TemporaryDirectory() as other_td:
            other_ws = Path(other_td).resolve()
            res = R.handle("POST", "/observations/import", "", JSON_H, LOCAL, json.dumps(bundle).encode("utf-8"), other_ws, ENV_ON)
            self.assertEqual((res[0], json.loads(res[2])["imported"]), (200, 2))

    def test_import_validation_and_gating_are_atomic(self) -> None:
        self._call("POST", "/observation", headers=JSON_H, body=json.dumps({"kind": "note", "message": "seed"}).encode("utf-8"))
        self.assertEqual(self._call("POST", "/observations/import", headers={"Content-Type": "text/plain"}, body=b"{}")[0], 415)
        self.assertEqual(self._call("POST", "/observations/import", headers=JSON_H, body=b"{bad")[0], 400)
        self.assertEqual(self._call("POST", "/observations/import", headers=JSON_H, body=b" " * (8 * 1024 * 1024 + 1))[0], 413)
        self.assertEqual(self._call("POST", "/observations/import", headers=JSON_H, host="8.8.8.8", body=b"{}")[0], 403)
        self.assertEqual(self._call("POST", "/observations/import", headers=JSON_H, env={}, body=b"{}")[0], 404)

        bad_batch = {"observations": [{"kind": "note", "message": "ok"}, {"kind": "bogus", "message": "bad"}]}
        res = self._call("POST", "/observations/import", headers=JSON_H, body=json.dumps(bad_batch).encode("utf-8"))
        self.assertEqual((res[0], json.loads(res[2])["error"]), (400, "invalid_record"))
        self.assertEqual(len(S.list_observations(self.ws, status="all")), 1)


@unittest.skipUnless(shutil.which("node"), "Node.js required")
class TestObservationHudTraceExportDirtyUx(unittest.TestCase):
    def test_hud_trace_chips_export_import_and_collapsed_dirty(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            bundle_path = Path(td) / "bundle.js"
            bundle_path.write_text(observation_assets.hud_bundle(), encoding="utf-8")
            proc = subprocess.run(
                ["node", str(UX_TRACE_DRIVER), str(bundle_path)],
                capture_output=True, text=True, encoding="utf-8", timeout=30,
            )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout)
        self.assertTrue(out["cardHasTraceChip"])
        self.assertEqual(out["plainCardCount"], 1)
        self.assertTrue(out["collapsedSelectedNull"])
        self.assertTrue(out["collapsedDirtyBadge"])
        self.assertTrue(out["dirtyClearedAfterSave"])
        self.assertEqual(out["restoredFinished"], {"id": "rec-abc123", "count": 12, "restored": True})
        self.assertTrue(out["composerHasTraceChip"])
        self.assertFalse(out["patchKeepHasTimeline"])
        self.assertEqual(out["patchClearedTrace"], {"rid": None, "win": None, "tl": []})
        self.assertTrue(out["hasExportImportBtns"])
        self.assertTrue(out["exportOk"])
        self.assertEqual(out["exportStatus"], "Exported 2 observations")
        self.assertEqual(out["badImportStatus"], "Import failed: invalid JSON")
        self.assertEqual(out["postCallsAfterBad"], 0)
        self.assertEqual(out["importStatus"], "Imported 1, updated 0, skipped 1, links dropped 1 (target not in the file)")
        self.assertEqual(out["postCallsAfterGood"], 1)
        self.assertEqual(out["drawerCountAfterImport"], 3)


@unittest.skipUnless(shutil.which("node"), "Node.js required")
class TestObservationHudControlsUx(unittest.TestCase):
    """OBS-051..054: pill anchoring, Record/Stop toggle, Pick toggle-off, tooltips."""

    def test_pill_anchor_record_toggle_pick_toggle_and_tooltips(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            bundle_path = Path(td).resolve() / "bundle.js"
            bundle_path.write_text(observation_assets.hud_bundle(), encoding="utf-8")
            proc = subprocess.run(
                ["node", str(UX_CONTROLS_DRIVER), str(bundle_path)],
                capture_output=True, text=True, encoding="utf-8", timeout=30,
            )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout)
        self.assertTrue(out["noStopButton"])
        self.assertTrue(out["pillStableAcrossToggle"])
        self.assertTrue(out["cardClosedAgain"])
        self.assertEqual(out["recLog"], ["record", "stop"])
        self.assertEqual((out["recLabelWhileRecording"], out["recLabelIdle"]), ("Stop (2)", "Record"))
        self.assertEqual(out["pickLog"], ["pick", "exit"])
        self.assertTrue(out["tooltips"])


class TestObservationSession4Backend(unittest.TestCase):
    """OBS-101 (4000-char message), OBS-109 (append-only traces), OBS-111 (resolution survives reopen)."""

    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.ws = Path(self._td.name).resolve()

    def _call(self, method: str, path: str, body: dict | None = None):
        raw = json.dumps(body).encode("utf-8") if body is not None else b""
        st, _, out = R.handle(method, path, "", JSON_H, LOCAL, raw, self.ws, ENV_ON)
        return st, json.loads(out) if out else {}

    def test_message_cap_is_4000_and_stays_under_record_budget(self) -> None:
        self.assertEqual(S.MAX_MESSAGE, 4000)
        st, _ = self._call("POST", "/observation", {"kind": "note", "message": "é" * 4000})
        self.assertEqual(st, 201)
        self.assertEqual(len(S.get_observation(self.ws, "OBS-001")["message"]), 4000)
        self.assertLess(len(("é" * 4000).encode("utf-8")), S.MAX_RECORD_BYTES // 4)

    def test_add_trace_appends_without_overwriting_legacy_and_remove_by_id(self) -> None:
        first = {"kind": "idea", "message": "t", "recording_id": "rec-1", "window": {"w": 1}, "timeline": [{"t": 1, "type": "click"}]}
        self._call("POST", "/observation", first)
        new = {"recording_id": "rec-2", "window": {"w": 2}, "timeline": [{"t": i} for i in range(80)]}
        st, _ = self._call("PATCH", "/observations/OBS-001", {"add_trace": new})
        self.assertEqual(st, 200)
        e = S.get_observation(self.ws, "OBS-001")
        self.assertEqual([t["recording_id"] for t in e["traces"]], ["rec-1", "rec-2"])
        self.assertEqual((e["recording_id"], len(e["traces"][1]["timeline"])), ("rec-2", 50))
        row = self._call("GET", "/observations")[1]["observations"][0]
        self.assertEqual([(t["recording_id"], t["count"]) for t in row["traces"]], [("rec-1", 1), ("rec-2", 50)])
        self._call("PATCH", "/observations/OBS-001", {"remove_trace": "rec-2"})
        e = S.get_observation(self.ws, "OBS-001")
        self.assertEqual((e["recording_id"], [t["recording_id"] for t in e["traces"]]), ("rec-1", ["rec-1"]))
        self._call("PATCH", "/observations/OBS-001", {"remove_trace": "rec-1"})
        self.assertEqual(S.get_observation(self.ws, "OBS-001")["recording_id"], None)

    def test_trace_cap_and_validation(self) -> None:
        self._call("POST", "/observation", {"kind": "note", "message": "cap"})
        answers = [self._call("PATCH", "/observations/OBS-001", {"add_trace": {"recording_id": f"rec-{i}", "timeline": []}})[0]
                   for i in range(12)]
        self.assertEqual(answers, [200] * 10 + [400] * 2)  # OBS-052: refused, never pushed out
        ids = [t["recording_id"] for t in S.get_observation(self.ws, "OBS-001")["traces"]]
        self.assertEqual((len(ids), ids[0], ids[-1]), (10, "rec-0", "rec-9"))
        self.assertEqual(self._call("PATCH", "/observations/OBS-001", {"add_trace": {"timeline": []}})[0], 400)
        self.assertEqual(self._call("PATCH", "/observations/OBS-001", {"add_trace": "nope"})[0], 400)

    def test_reopen_preserves_resolution_context(self) -> None:
        self._call("POST", "/observation", {"kind": "idea", "message": "ctx"})
        cat = S.load_catalog(self.ws)
        cat["observations"][0].update({"resolution": "fixed", "linked_commit": "abc1234"})
        S.save_catalog(self.ws, cat)
        self._call("PATCH", "/observations/OBS-001", {"status": "resolved"})
        self._call("PATCH", "/observations/OBS-001", {"status": "open"})
        row = self._call("GET", "/observations")[1]["observations"][0]
        self.assertEqual((row["status"], row["resolution"], row["linked_commit"]), ("open", "fixed", "abc1234"))


S4_DRIVER = ROOT / "tests" / "fixtures" / "hud" / "ux_session4_driver.js"


@unittest.skipUnless(shutil.which("node"), "Node.js required")
class TestObservationHudSession4Ux(unittest.TestCase):
    """OBS-101..103, 109, 111..112, 131..132 against the real HUD bundle in a Node VM."""

    @classmethod
    def setUpClass(cls) -> None:
        with tempfile.TemporaryDirectory() as td:
            bundle_path = Path(td).resolve() / "bundle.js"
            bundle_path.write_text(observation_assets.hud_bundle(), encoding="utf-8")
            proc = subprocess.run(
                ["node", str(S4_DRIVER), str(bundle_path)],
                capture_output=True, text=True, encoding="utf-8", timeout=30,
            )
        if proc.returncode != 0:
            raise AssertionError(proc.stderr)
        cls.out = json.loads(proc.stdout)

    def test_session4_hud_behaviors(self) -> None:
        out = self.out
        self.assertEqual(out["counterShort"], "10/4000")
        self.assertTrue(out["counterOver"])
        self.assertEqual(out["guardError"], "too_long")
        self.assertTrue(out["guardNoRequest"])
        self.assertTrue(out["fullMessageSent"])
        self.assertEqual(out["linkedPending"], ["OBS-001"])
        self.assertEqual(out["linkedPrefill"], "Follow-up to OBS-001: ")
        self.assertTrue(out["linkedChip"] and out["cardOpened"])
        self.assertEqual(out["postRelated"], ["OBS-001"])
        self.assertTrue(out["pendingClearedAfterSave"])
        self.assertEqual(out["patchAddTrace"], "rec-new")
        self.assertTrue(out["patchNoOverwrite"])
        self.assertEqual(out["removePatch"], {"remove_trace": "rec-a"})
        self.assertEqual((out["copied"], out["relInputFilled"]), (["OBS-003"], "OBS-003"))
        self.assertIn("OBS-000 [confirmed]: closed old one", out["exactPreview"])
        self.assertEqual(out["missingPreview"], "OBS-777 not found")
        for page in ("#live", "#videos"):
            self.assertIn(f'value="{page}"', out["pageOptions"])
        self.assertEqual(out["liveOnly"], ["OBS-001", "OBS-003"])
        self.assertEqual(out["afterChange"], ["#videos", ["OBS-002"]])
        self.assertEqual(out["focus"], {"focused": 1, "scrolled": 1, "hl": "true"})
        self.assertEqual(out["cardHtml"], {"copy": True, "linkNew": True, "prior": True, "removeTraces": 2, "preview": True})


    def test_milestone2_composer_and_drawer_guards(self) -> None:
        m2 = self.out["m2"]
        self.assertEqual((m2["chipsBefore"], m2["chipsAfter"]), (2, 1))  # per-trace chips, one removed
        self.assertEqual(m2["blank"], ["empty", True])  # whitespace message on edit: no request
        self.assertEqual(m2["removeSeq"], [2, {"remove_trace": "rec-a"}, False])  # remove_trace, never traces: []
        self.assertEqual(m2["openTraces"], ["rec-a", "rec-b"])  # drawer `open` passes traces[]
        self.assertIn("Finish or cancel editing OBS-001", m2["linkBlocked"])
        self.assertEqual(m2["followReset"], [["OBS-002"], "Follow-up to OBS-002: "])
        self.assertEqual(m2["drawerCounter"], [True, "true"])
        self.assertEqual(m2["saveTooLong"], [True, True])
        self.assertEqual(m2["saveHttpFail"], ["Save failed (500): boom", True])  # draft kept on failure

    def test_milestone2_trace_link_jump_copy_and_render_guards(self) -> None:
        m2 = self.out["m2"]
        self.assertEqual(m2["attachFail"], ["rec-z", True])  # HTTP 500 keeps the recording
        self.assertEqual(m2["attachNoEcho"], "rec-z")  # 2xx without echoed traces[] keeps it too
        self.assertIsNone(m2["attachOk"])  # confirmed attach clears it
        self.assertEqual(m2["linkDup"], [True, "OBS-002 is already linked to OBS-001"])
        self.assertEqual(m2["linkHttp"], "Link failed (500): boom")
        self.assertEqual(m2["jumpLocal"], ["", "all"])
        self.assertEqual(m2["jumpRemote"], ["", "all", "all"])
        self.assertEqual(m2["previewRace"], "OBS-777 not found")  # stale slow lookup is dropped
        self.assertEqual(m2["copyFallback"], [True, 1])  # clipboard rejection -> execCommand
        self.assertEqual(m2["pageStatus"], "2/3 matching")
        self.assertEqual(m2["pageKeys"], [True, "#live"])
        self.assertEqual(m2["legacyRemove"], [1, False])  # remove button only when the card is open
        self.assertTrue(m2["editorCounter"])


if __name__ == "__main__":
    unittest.main()
