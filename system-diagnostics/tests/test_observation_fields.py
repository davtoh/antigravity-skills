"""Direct tests for observation_fields.py."""
import sys
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import observation_fields as f
import observation_import_apply as apply


class ObservationFieldsTests(unittest.TestCase):
    def test_normalize_elements(self):
        self.assertEqual(f.normalize_elements(None, selector=" #a "), [{"selector": "#a", "rect": None, "attrs": {}}])
        self.assertEqual(f.normalize_elements(None), [])
        out = f.normalize_elements([{"selector": "#a"}, {"selector": "#a"}, {"selector": "#b"}])
        self.assertEqual([x["selector"] for x in out], ["#a", "#b"])
        with self.assertRaises(ValueError):
            f.normalize_elements([{"selector": " "}])
        with self.assertRaises(ValueError):
            f.normalize_elements("x")

    def test_elements_cap_and_sync_primary(self):
        many = [{"selector": f"#e{i}"} for i in range(f.MAX_ELEMENTS + 5)]
        self.assertEqual(len(f.normalize_elements(many)), f.MAX_ELEMENTS)
        t = {"elements": [{"selector": "#x", "rect": {"w": 1}, "attrs": {"k": "v"}}]}
        f.sync_primary_element(t)
        self.assertEqual((t["selector"], t["rect"], t["attrs"]), ("#x", {"w": 1}, {"k": "v"}))
        t = {"elements": []}
        f.sync_primary_element(t)
        self.assertEqual((t["selector"], t["rect"]), ("", None))

    def test_normalize_related_ids(self):
        self.assertEqual(f.normalize_related_ids(["obs-2", "OBS-2", "OBS-1", "OBS-9"], self_id="obs-9"), ["OBS-2", "OBS-1"])
        self.assertEqual(f.normalize_related_ids(None), [])
        with self.assertRaises(ValueError):
            f.normalize_related_ids(["bad"])
        with self.assertRaises(ValueError):
            f.normalize_related_ids("OBS-1")

    def test_normalize_traces(self):
        out = f.normalize_traces([{"recording_id": "r1", "timeline": list(range(100))}, {"recording_id": "r1"}])
        self.assertEqual(len(out), 1)
        out = f.normalize_traces([{"recording_id": "r1", "timeline": list(range(100))}], max_timeline=5)
        self.assertEqual(out[0]["timeline"], [95, 96, 97, 98, 99])
        self.assertEqual(f.normalize_traces(None), [])
        with self.assertRaises(ValueError):
            f.normalize_traces([{"timeline": []}])
        with self.assertRaises(ValueError):
            f.normalize_traces({})

    def test_validate_import_payload(self):
        self.assertEqual(f.validate_import_payload({"observations": [{"a": 1}]}), [{"a": 1}])
        for bad in ([], {"observations": "x"}, {"observations": [1]},
                    {"observations": [{}] * (f.MAX_IMPORT_ITEMS + 1)}):
            with self.assertRaises(ValueError):
                f.validate_import_payload(bad)

    def test_apply_import_metadata(self):
        entry = {}
        f.apply_import_metadata(
            entry,
            {"status": "open", "occurrence_count": "0", "last_seen": " t ", "root_cause": "rc", "missed_by": "a"},
            ("open", "resolved"), lambda v: [v],
        )
        self.assertEqual(entry, {"status": "open", "occurrence_count": 1, "last_seen": "t", "root_cause": "rc", "missed_by": ["a"]})
        for bad in ({"status": "nope"}, {"occurrence_count": True}, {"occurrence_count": "x"}):
            with self.assertRaises(ValueError):
                f.apply_import_metadata({}, bad, ("open",), list)

    def test_merge_imported_entry(self):
        cand = {k: None for k in f.MUTABLE_IMPORT_FIELDS}
        cand.update(status="resolved", fingerprint="fp", occurrence_count=3)
        ex = dict(cand, status="open", occurrence_count=1)
        self.assertTrue(f.merge_imported_entry(ex, cand, "NOW"))
        self.assertEqual((ex["status"], ex["occurrence_count"], ex["last_seen"]), ("resolved", 3, "NOW"))
        self.assertEqual(ex["history"][0]["from"], "open")
        self.assertFalse(f.merge_imported_entry(ex, cand, "LATER"))

    def test_apply_import_candidates(self):
        base = {k: None for k in f.MUTABLE_IMPORT_FIELDS}
        entries = [dict(base, id="OBS-001", fingerprint="fp1", status="open")]
        cands = [dict(base, id="OBS-001", fingerprint="fp1", status="resolved"),
                 dict(base, id="OBS-050", fingerprint="fp2", status="open")]
        ids = iter(["OBS-002"])
        res = apply.apply_import_candidates(entries, cands, lambda: next(ids), "NOW")
        rows = [{"name": "Unsorted", "imported": 1, "updated": 1, "skipped": 0}]
        self.assertEqual(res, ({"imported": 1, "updated": 1, "skipped": 0, "dropped_links": [], "projects": rows}, True))
        self.assertEqual([e["id"] for e in entries], ["OBS-001", "OBS-002"])


if __name__ == "__main__":
    unittest.main()
