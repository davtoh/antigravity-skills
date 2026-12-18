"""Direct tests for observation_queries.py."""
import sys
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import observation_queries as q

ST = ("open", "confirmed", "resolved")


def e(i, status="open", kind="bug", seen="2024-01-01"):
    return {"id": f"OBS-{i:03d}", "fingerprint": f"fp{i}", "status": status, "kind": kind, "last_seen": seen}


class ObservationQueriesTests(unittest.TestCase):
    def test_strip_forbidden_recurses(self):
        data = {"Token": 1, "a": [{"token": 2, "ok": 3}], "b": {"TOKEN": 4, "c": 5}}
        self.assertEqual(q.strip_forbidden(data, ("token",)), {"a": [{"ok": 3}], "b": {"c": 5}})

    def test_summarize_and_ids(self):
        cat = {"observations": [e(1), e(2, "resolved"), e(3)]}
        self.assertEqual(q.summarize_entries(cat, ST), {"total": 3, "open": 2, "confirmed": 0, "resolved": 1})
        self.assertEqual(q.id_num({"id": "OBS-042"}), 42)
        self.assertEqual(q.id_num({"id": "weird"}), 0)

    def test_allocate_id_never_goes_back(self):
        self.assertEqual(q.allocate_id({"observations": []}), "OBS-001")
        cat = {"observations": [e(1), e(7), {"id": "x"}], "highest_id": "junk"}
        self.assertEqual([q.allocate_id(cat), q.allocate_id(cat)], ["OBS-008", "OBS-009"])
        cat["observations"] = []
        self.assertEqual(q.allocate_id(cat), "OBS-010")

    def test_find_entry_case_insensitive(self):
        cat = {"observations": [e(1), e(2)]}
        self.assertEqual(q.find_entry(cat, "obs-002")["id"], "OBS-002")
        self.assertEqual(q.find_entry(cat, " FP1 ")["id"], "OBS-001")
        self.assertIsNone(q.find_entry(cat, "nope"))

    def test_parse_missed_by(self):
        self.assertEqual(q.parse_missed_by("A, b,,", ("a", "b")), ["a", "b"])
        self.assertEqual(q.parse_missed_by(None, ("a",)), [])
        with self.assertRaises(ValueError):
            q.parse_missed_by("zzz", ("a",))

    def test_filter_and_sort(self):
        es = [e(1, seen="2024-01-01"), e(2, "resolved", seen="2024-03-01"), e(3, kind="ux", seen="2024-02-01")]
        act = q.filter_and_sort(es, active_statuses=("open",))
        self.assertEqual([x["id"] for x in act], ["OBS-003", "OBS-001"])
        self.assertEqual([x["id"] for x in q.filter_and_sort(es, active_statuses=("open",), status="all", sort="id_desc")],
                         ["OBS-003", "OBS-002", "OBS-001"])
        self.assertEqual(len(q.filter_and_sort(es, active_statuses=(), status="all", limit=2)), 2)
        self.assertEqual(len(q.filter_and_sort(es, active_statuses=(), status="all", limit=0)), 3)
        self.assertEqual([x["id"] for x in q.filter_and_sort(es, active_statuses=(), status="all", kind="ux")], ["OBS-003"])
        with self.assertRaises(ValueError):
            q.filter_and_sort(es, active_statuses=(), sort="bogus")


if __name__ == "__main__":
    unittest.main()
