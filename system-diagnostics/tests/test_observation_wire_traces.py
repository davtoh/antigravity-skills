#!/usr/bin/env python3
"""Wire-level `traces[]` coverage: PATCH ops, legacy sync, dedup merge, export/import round trip (Milestone 2)."""

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import observation_routes as R

ENV_ON = {"FRONTIER_DEBUG_OBSERVATIONS": "1"}
JSON_H = {"Content-Type": "application/json"}
LOCAL = "127.0.0.1"
EV = [{"t": 1, "type": "click", "target": "#a"}]


class TestWireTraces(unittest.TestCase):
    def setUp(self):
        self.ws = Path(tempfile.mkdtemp(prefix="sysdiag_traces_")).resolve()
        self.addCleanup(shutil.rmtree, self.ws, ignore_errors=True)

    def call(self, method, path, query="", body=None, ws=None):
        raw = json.dumps(body).encode() if body is not None else b""
        status, _, out = R.handle(method, path, query, JSON_H, LOCAL, raw, ws or self.ws, ENV_ON)
        return status, json.loads(out)

    def post(self, rec, ws=None):
        return self.call("POST", "/observation", body=rec, ws=ws)

    def patch(self, obs_id, body):
        return self.call("PATCH", f"/observations/{obs_id}", body=body)

    def rids(self, entry):
        return [t["recording_id"] for t in entry["traces"]]

    def test_legacy_post_is_hydrated_then_add_and_remove_trace_mirror_primary(self):
        _, created = self.post({"kind": "note", "message": "t", "recording_id": "rec-1", "window": {"started_at": "a"}, "timeline": EV})
        obs_id = created["id"]
        st, full = self.call("GET", f"/observations/{obs_id}")
        self.assertEqual((st, self.rids(full)), (200, ["rec-1"]))
        _, added = self.patch(obs_id, {"add_trace": {"recording_id": "rec-2", "window": None, "timeline": EV}})
        self.assertEqual((self.rids(added), added["recording_id"]), (["rec-1", "rec-2"], "rec-2"))
        _, removed = self.patch(obs_id, {"remove_trace": "rec-2"})
        self.assertEqual((self.rids(removed), removed["recording_id"], removed["timeline"]), (["rec-1"], "rec-1", EV))
        row = next(r for r in self.call("GET", "/observations")[1]["observations"] if r["id"] == obs_id)
        self.assertEqual(row["traces"], [{"recording_id": "rec-1", "window": {"started_at": "a"}, "count": 1}])

    def test_patching_legacy_fields_keeps_traces_in_step(self):
        _, created = self.post({"kind": "note", "message": "legacy", "recording_id": "rec-1", "timeline": EV})
        obs_id = created["id"]
        _, swapped = self.patch(obs_id, {"recording_id": "rec-9", "timeline": EV * 2})
        self.assertEqual(self.rids(swapped), ["rec-9"])
        self.assertEqual(len(swapped["traces"][0]["timeline"]), 2)
        _, cleared = self.patch(obs_id, {"recording_id": None, "window": None, "timeline": []})
        self.assertEqual((cleared["traces"], cleared["recording_id"]), ([], None))
        st, bad = self.patch(obs_id, {"traces": [{"window": {}}]})
        self.assertEqual((st, bad["error"]), (400, "invalid_record"))

    def test_deduplicated_post_merges_related_ids_and_adopts_first_trace(self):
        base = {"kind": "note", "message": "same note"}
        self.assertEqual(self.post(base)[0], 201)
        st, merged = self.post({**base, "related_ids": ["OBS-005"], "recording_id": "rec-x", "timeline": EV})
        self.assertEqual((st, merged["deduplicated"]), (200, True))
        st, again = self.post({**base, "related_ids": ["OBS-006", "OBS-005"], "recording_id": "rec-y", "timeline": EV})
        _, full = self.call("GET", f"/observations/{again['id']}")
        self.assertEqual(full["related_ids"], ["OBS-005", "OBS-006"])
        self.assertEqual(self.rids(full), ["rec-x"])  # a later dedup never replaces an existing trace

    def test_export_import_roundtrip_keeps_traces_and_linked_plan(self):
        _, created = self.post({"kind": "note", "message": "export me", "recording_id": "rec-1", "timeline": EV})
        self.patch(created["id"], {"add_trace": {"recording_id": "rec-2", "window": None, "timeline": EV}})
        _, bundle = self.call("GET", "/observations/export")
        self.assertEqual(self.rids(bundle["observations"][0]), ["rec-1", "rec-2"])
        bundle["observations"][0]["linked_plan"] = "plan_x"
        other = Path(tempfile.mkdtemp(prefix="sysdiag_traces_b_")).resolve()
        self.addCleanup(shutil.rmtree, other, ignore_errors=True)
        st, res = self.call("POST", "/observations/import", body=bundle, ws=other)
        self.assertEqual((st, res["imported"]), (200, 1))
        row = self.call("GET", "/observations", ws=other)[1]["observations"][0]
        self.assertEqual([t["recording_id"] for t in row["traces"]], ["rec-1", "rec-2"])
        self.assertEqual((row["linked_plan"], row["recording_id"]), ("plan_x", "rec-2"))
        self.assertEqual(self.call("POST", "/observations/import", body=bundle, ws=other)[1]["skipped"], 1)
        bundle["observations"][0]["traces"].pop()
        self.assertEqual(self.call("POST", "/observations/import", body=bundle, ws=other)[1]["updated"], 1)


if __name__ == "__main__":
    unittest.main()
