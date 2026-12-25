#!/usr/bin/env python3
"""A recording in parts (OBS-052) in the store: `group` and `part`, the refusal over 10 traces, import, pull, correlation and show."""

import contextlib
import copy
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import observation_cli as cli  # noqa: E402
import observation_correlate as correlate  # noqa: E402
import observation_merge as merge  # noqa: E402
import observation_routes as R  # noqa: E402
import observation_store as store  # noqa: E402

ENV_ON = {"FRONTIER_DEBUG_OBSERVATIONS": "1"}
JSON_H = {"Content-Type": "application/json"}
GROUP = "rec-abc123"
ENTRY_LIMIT = 1024 * 1024


def trace(rid, first=0, count=1, **extra):
    events = [{"t": first + i, "type": "click", "target": f"#e{first + i}"} for i in range(count)]
    return {"recording_id": rid, "window": {}, "timeline": events, **extra}


def part(n, count=2, pad=""):
    """Part *n* of the recording GROUP; *pad* makes its events larger."""
    out = trace(GROUP if n == 1 else f"{GROUP}-p{n}", first=n * 100, count=count, group=GROUP, part=n)
    for ev in out["timeline"]:
        ev["target"] += pad
    return out


class PartsCase(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="sysdiag_parts_")).resolve()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.ws = self.workspace("main")

    def workspace(self, name):
        ws = self.root / name
        ws.mkdir()
        return ws

    def call(self, method, path, body=None, ws=None):
        raw = json.dumps(body).encode() if body is not None else b""
        status, _, out = R.handle(method, path, "", JSON_H, "127.0.0.1", raw, ws or self.ws, ENV_ON)
        return status, json.loads(out)

    def new(self, message="m", **fields):
        status, res = self.call("POST", "/observation", {"kind": "note", "message": message, **fields})
        self.assertEqual(status, 201, res)
        return res["id"]

    def add(self, obs_id, item):
        return self.call("PATCH", f"/observations/{obs_id}", {"add_trace": item})

    def entry(self, obs_id):
        return self.call("GET", f"/observations/{obs_id}")[1]

    def full(self):
        """An observation that holds 10 traces."""
        obs_id = self.new()
        for i in range(10):
            self.assertEqual(self.add(obs_id, trace(f"rec-{i}"))[0], 200)
        return obs_id


class TestPartFields(PartsCase):
    def test_parts_are_kept_and_listed(self):
        obs_id = self.new(traces=[part(1)])
        self.assertEqual(self.add(obs_id, part(2))[0], 200)
        self.assertEqual([(t["group"], t["part"]) for t in self.entry(obs_id)["traces"]], [(GROUP, 1), (GROUP, 2)])
        row = self.call("GET", "/observations")[1]["observations"][0]
        self.assertEqual([(t["group"], t["part"], t["count"]) for t in row["traces"]], [(GROUP, 1, 2), (GROUP, 2, 2)])

    def test_a_trace_without_parts_looks_as_before(self):
        obs_id = self.new(traces=[trace("rec-1")])
        self.assertEqual(set(self.entry(obs_id)["traces"][0]), {"recording_id", "window", "timeline"})

    def test_wrong_values_are_refused(self):
        obs_id = self.new()
        for bad in ({"group": GROUP}, {"part": 1}, {"group": GROUP, "part": 0}, {"group": GROUP, "part": 6}, {"group": GROUP, "part": "1"},
                    {"group": GROUP, "part": True}, {"group": 7, "part": 1}, {"group": "", "part": 1}, {"group": "x" * 65, "part": 1}):
            with self.subTest(bad=bad):
                status, res = self.add(obs_id, trace("rec-1", **bad))
                self.assertEqual((status, res["error"]), (400, "invalid_record"))
        self.assertEqual(self.entry(obs_id)["traces"], [])


class TestTraceLimit(PartsCase):
    def refused(self, answer):
        status, res = answer
        self.assertEqual((status, res["error"]), (400, "invalid_record"))
        self.assertIn("at most 10 traces", res["message"])

    def test_the_eleventh_trace_is_refused_and_nothing_changes(self):
        obs_id = self.full()
        before = self.entry(obs_id)
        self.refused(self.call("PATCH", f"/observations/{obs_id}", {"message": "edited", "add_trace": trace("rec-new")}))
        self.assertEqual(self.entry(obs_id), before)

    def test_a_list_of_eleven_is_refused(self):
        eleven = [trace(f"rec-{i}") for i in range(11)]
        self.refused(self.call("POST", "/observation", {"kind": "note", "message": "m", "traces": eleven}))
        self.assertEqual(self.call("GET", "/observations")[1]["count"], 0)
        self.refused(self.call("PATCH", f"/observations/{self.new()}", {"traces": eleven}))

    def test_the_same_recording_replaces_and_a_removal_makes_room(self):
        obs_id = self.full()
        status, res = self.add(obs_id, trace("rec-3", count=4))
        self.assertEqual((status, len(res["traces"]), len(res["timeline"])), (200, 10, 4))
        self.call("PATCH", f"/observations/{obs_id}", {"remove_trace": "rec-0"})
        self.assertEqual(self.add(obs_id, trace("rec-new"))[0], 200)

    def test_one_patch_can_remove_and_add(self):
        obs_id = self.full()
        status, res = self.call("PATCH", f"/observations/{obs_id}", {"remove_trace": "rec-0", "add_trace": trace("rec-new")})
        self.assertEqual((status, len(res["traces"]), res["recording_id"]), (200, 10, "rec-new"))


class TestLargeEntry(PartsCase):
    def large(self):
        """An entry over 64 KB, stored one part at a time."""
        obs_id = self.new()
        for n in range(1, 6):
            self.assertEqual(self.add(obs_id, part(n, count=50, pad="x" * 250))[0], 200)
        entry = self.entry(obs_id)
        self.assertGreater(len(json.dumps(entry)), store.MAX_RECORD_BYTES)
        return entry

    def test_export_and_import_keep_the_parts(self):
        entry = self.large()
        bundle = self.call("GET", "/observations/export")[1]
        target = self.workspace("target")
        status, res = self.call("POST", "/observations/import", bundle, ws=target)
        self.assertEqual((status, res.get("imported")), (200, 1), res)
        self.assertEqual(store.list_observations(target, limit=0)[0]["traces"], entry["traces"])

    def test_pull_takes_it(self):
        entry = self.large()
        catalog = {"observations": []}
        self.assertEqual(merge.merge_remote(catalog, copy.deepcopy(entry), "http://127.0.0.1:9"), "new")
        self.assertEqual(catalog["observations"][0]["traces"], entry["traces"])

    def test_an_entry_over_the_limit_is_refused_by_name(self):
        big = {"id": "OBS-007", "kind": "note", "message": "big", "attrs": {"text": "x" * ENTRY_LIMIT}}
        status, res = self.call("POST", "/observations/import", {"observations": [big]})
        self.assertEqual(status, 400)
        self.assertIn("OBS-007", res["message"])
        self.assertIn(str(ENTRY_LIMIT), res["message"])

    def test_one_request_keeps_its_limit(self):
        with self.assertRaisesRegex(ValueError, str(store.MAX_RECORD_BYTES)):
            store.add_observation(self.ws, {"kind": "note", "message": "m", "attrs": {"text": "x" * store.MAX_RECORD_BYTES}})


class TestReaders(PartsCase):
    def show(self, obs_id):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli._show_one(self.ws, self.entry(obs_id), False)
        return out.getvalue()

    def test_show_prints_the_whole_recording_in_part_order(self):
        obs_id = self.new(traces=[trace("rec-old", first=900)])
        for n in (1, 3, 2):
            self.add(obs_id, part(n))
        text = self.show(obs_id)
        targets = [json.loads(line.split("timeline: ", 1)[1])["target"] for line in text.splitlines() if "timeline: " in line]
        self.assertEqual(targets, ["#e100", "#e101", "#e200", "#e201", "#e300", "#e301"])
        self.assertIn("recordings: rec-old (1 event), rec-abc123 (6 events in 3 parts)", text)

    def test_show_of_one_recording_is_as_before(self):
        text = self.show(self.new(traces=[trace("rec-1", count=2)]))
        self.assertEqual(text.count("timeline: "), 2)
        self.assertNotIn("recordings:", text)

    def test_an_exception_during_any_part_is_correlated(self):
        obs_id = self.new(traces=[part(1)])
        self.add(obs_id, part(2))
        folder = self.root / "traces"
        folder.mkdir()
        rows = [{"fingerprint": "TRC-A", "context": {"recording_id": GROUP}}, {"fingerprint": "TRC-B", "context": {"recording_id": "rec-other"}}]
        (folder / "trace_20261224.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
        self.assertEqual(correlate.correlate(self.entry(obs_id), folder), ["TRC-A"])


if __name__ == "__main__":
    unittest.main()
