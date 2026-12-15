"""Tests for plan_ledger_export: determinism, stripped fields, no-op rewrite, malformed input, discover skip."""

import contextlib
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

import plan_ledger_export as le  # noqa: E402
import plan_status  # noqa: E402

STATE = {
    "slug": "p", "title": "P", "plan_path": ".TODO/p.md", "status": "completed", "updated_at": "2026-01-01T00:00:00+00:00",
    "milestones": [{"index": 1, "title": "A", "total_tasks": 2, "completed_tasks": 2, "status": "completed", "commit_sha": "abc1234"}],
    "parent_plan": {"slug": "m", "milestone": 1, "plan_path": "/abs/m.md"},
}
RETRO = [{"milestone_index": 1, "timestamp": "2026-01-01T00:00:00+00:00", "cid": "x-1", "went_well": ["ok"],
          "learn_candidates": ["lesson", "pending:abc", "/Users/me/x"], "tool_gaps": [], "skill_learn_candidates": []}]


class LedgerExportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.root, True)
        pdir = self.root / ".frontier" / "plans" / "p"
        pdir.mkdir(parents=True)
        (pdir / "state.json").write_text(json.dumps(STATE), encoding="utf-8")
        (pdir / "retrospectives.json").write_text(json.dumps(RETRO), encoding="utf-8")
        self.out = self.root / ".TODO" / "ledger" / "p.json"

    def test_export_strips_volatile_fields(self) -> None:
        self.assertTrue(le.export_plan(self.root, "p"))
        text = self.out.read_text(encoding="utf-8")
        for bad in ("2026-01-01", "abc1234", "pending:", "/Users/me", "x-1", "/abs/m.md"):
            self.assertNotIn(bad, text)
        doc = json.loads(text)
        self.assertEqual(doc["milestones"]["p#1"]["status"], "completed")
        self.assertEqual(doc["retrospectives"]["p#1"]["went_well"], ["ok"])
        self.assertEqual(doc["learn"]["project"], ["lesson"])
        self.assertEqual(doc["parent"], {"slug": "m", "milestone": 1})

    def test_deterministic_and_noop_when_unchanged(self) -> None:
        le.export_plan(self.root, "p")
        first = self.out.read_bytes()
        mtime = self.out.stat().st_mtime_ns
        self.assertFalse(le.export_plan(self.root, "p"))
        self.assertEqual(self.out.read_bytes(), first)
        self.assertEqual(self.out.stat().st_mtime_ns, mtime)
        self.assertTrue(first.endswith(b"\n") and b"\r" not in first)

    def test_malformed_input_warns_and_skips(self) -> None:
        (self.root / ".frontier" / "plans" / "p" / "retrospectives.json").write_text("{bad", encoding="utf-8")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertTrue(le.export_plan(self.root, "p"))
        self.assertIn("malformed", err.getvalue())
        (self.root / ".frontier" / "plans" / "p" / "state.json").write_text("{bad", encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertFalse(le.export_plan(self.root, "p"))
        self.assertFalse(le.export_plan(self.root, "missing"))

    def test_global_export_spikes_without_folded_learn(self) -> None:
        (self.root / ".TODO").mkdir(exist_ok=True)
        self.assertFalse(le.export_global(self.root))
        sd = self.root / ".frontier" / "spikes" / "s"
        sd.mkdir(parents=True)
        (sd / "state.json").write_text(json.dumps({"slug": "s", "verdict": "pass", "closed": "2026-01-01"}), encoding="utf-8")
        self.assertTrue(le.export_global(self.root))
        doc = json.loads((self.root / ".TODO" / "ledger" / "_global.json").read_text(encoding="utf-8"))
        self.assertEqual(doc["spikes"], [{"slug": "s", "verdict": "pass"}])
        self.assertNotIn("folded_learn", doc)

    def test_global_export_refreshes_old_file_without_spikes(self) -> None:
        out = self.root / ".TODO" / "ledger" / "_global.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({"schema": 1, "spikes": [], "folded_learn": "old"}), encoding="utf-8")
        self.assertTrue(le.export_global(self.root))
        self.assertEqual(json.loads(out.read_text(encoding="utf-8")), {"schema": 1, "spikes": []})

    def test_plan_status_ignores_ledger_dir(self) -> None:
        (self.root / ".TODO").mkdir(exist_ok=True)
        (self.root / ".TODO" / "p.md").write_text("# P\n\n## Milestone 1: A\n- [x] a\n", encoding="utf-8")
        le.export_plan(self.root, "p")
        (self.root / ".TODO" / "ledger" / "stray.md").write_text("# stray\n", encoding="utf-8")
        slugs = [r["slug"] for r in plan_status.collect_rows(self.root)]
        self.assertEqual(slugs, ["p"])

    def test_init_exports_portable_ledger(self) -> None:
        import plan_engine  # noqa: E402
        (self.root / ".TODO").mkdir(exist_ok=True)
        plan = self.root / ".TODO" / "b.md"
        plan.write_text("# Backlog\n\n- [ ] fix thing\n", encoding="utf-8")
        rc = plan_engine.main(["init", ".TODO/b.md", "--backlog", "--verify", "python -m unittest"], root=self.root)
        self.assertEqual(rc, 0)
        exported = self.root / ".TODO" / "ledger" / "b.json"
        self.assertTrue(exported.is_file(), f"Missing exported ledger at {exported}")
        doc = json.loads(exported.read_text(encoding="utf-8"))
        self.assertEqual(doc["slug"], "b")
        self.assertEqual(doc["milestones"]["b#1"]["status"], "active")


if __name__ == "__main__":
    unittest.main()
