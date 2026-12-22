"""Tests for plan_status: derived states, drift reasons, artifacts, read-only guarantee."""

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

import plan_engine  # noqa: E402
import plan_status as ps  # noqa: E402

sys.path.append(str(SCRIPTS_DIR.parents[1] / "system-diagnostics" / "tests"))
from _regress_fixtures import RepoCase, commit, git, needs_git, write  # noqa: E402

DONE = "# P\n\n## Milestone 1: A\n- [x] a\n- [x] b\n"
TODO = "# P\n\n## Milestone 1: A\n- [ ] a\n- [ ] b\n"
HALF = "# P\n\n## Milestone 1: A\n- [x] a\n- [ ] b\n"


class TestPlanStatus(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.root, True)
        (self.root / ".TODO").mkdir()

    def plan(self, slug: str, text: str) -> None:
        (self.root / ".TODO" / f"{slug}.md").write_bytes(text.encode("utf-8"))

    def ledger(self, slug: str, status: str, rel: str | None = None) -> None:
        d = self.root / ".frontier" / "plans" / slug
        d.mkdir(parents=True)
        data = {"slug": slug, "status": status, "plan_path": rel or f".TODO/{slug}.md"}
        (d / "state.json").write_bytes(json.dumps(data).encode("utf-8"))

    def rows(self) -> dict[str, dict]:
        return {r["slug"]: r for r in ps.collect_rows(self.root)}

    def test_contradicting_completed_header_is_only_a_note(self) -> None:
        self.plan("a", "# A\n> **Status: COMPLETED** | Signed off\n\n## Milestone 1: X\n- [ ] t\n")
        self.ledger("a", "in_progress")
        row = self.rows()["a"]
        self.assertEqual(row["state"], "not_started")
        self.assertEqual(row["drift"], [])
        self.assertEqual(row["notes"], ["header says completed, checkboxes say not_started"])

    def test_header_not_implemented_loses_to_ledger_completed(self) -> None:
        self.plan("b", "# B\n> **Status: NOT IMPLEMENTED.** Written long ago\n\n## Milestone 1: X\n- [x] t\n")
        self.ledger("b", "completed")
        row = self.rows()["b"]
        self.assertEqual(row["state"], "completed")
        self.assertEqual(row["drift"], [])
        self.assertEqual(len(row["notes"]), 1)

    def test_artifacts_are_classified_and_hidden_by_default(self) -> None:
        self.plan("learning_proposal_x", "# Note\nno milestones\n")  # discover_plans skips these; ledger still lists them
        self.ledger("learning_proposal_x", "in_progress")
        self.plan("thing_execution_report", "# R\n**Status:** DONE\n")
        rows = self.rows()
        self.assertEqual(rows["learning_proposal_x"]["state"], "artifact")
        self.assertEqual(rows["thing_execution_report"]["state"], "artifact")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            plan_engine.main(["plan-status", "--json"], root=self.root)
        self.assertEqual(json.loads(buf.getvalue())["plans"], [])

    def test_ledger_without_plan_file_is_stale(self) -> None:
        self.ledger("gone", "in_progress")
        self.assertEqual(self.rows()["gone"]["state"], "stale")

    def test_unchecked_markdown_is_not_started_and_half_is_in_progress(self) -> None:
        self.plan("todo", TODO)
        self.plan("half", HALF)
        self.plan("done", DONE)
        rows = self.rows()
        self.assertEqual(rows["todo"]["state"], "not_started")
        self.assertEqual(rows["half"]["state"], "in_progress")
        self.assertEqual(rows["done"]["state"], "completed")

    def test_legacy_plan_without_milestones_is_unknown(self) -> None:
        self.plan("legacy", "# Legacy\njust prose\n")
        self.ledger("legacy", "in_progress")
        self.assertEqual(self.rows()["legacy"]["state"], "unknown")

    def test_json_state_filter_and_strict_exit(self) -> None:
        self.plan("todo", TODO)
        self.plan("half", HALF)
        self.plan("a", "# A\n\n## Milestone 1: X\n- [ ] t\n")
        self.ledger("a", "completed")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = plan_engine.main(["plan-status", "--json", "--state", "in_progress"], root=self.root)
        out = json.loads(buf.getvalue())
        self.assertEqual(code, 0)
        self.assertEqual([p["slug"] for p in out["plans"]], ["half"])
        self.assertEqual(out["drifted"], 1)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(plan_engine.main(["plan-status", "--strict"], root=self.root), 1)

    def test_read_only_creates_nothing(self) -> None:
        self.plan("todo", TODO)
        before = {p.relative_to(self.root).as_posix() for p in self.root.rglob("*")}
        with contextlib.redirect_stdout(io.StringIO()):
            plan_engine.main(["plan-status"], root=self.root)
        after = {p.relative_to(self.root).as_posix() for p in self.root.rglob("*")}
        self.assertEqual(before, after)
        self.assertFalse((self.root / ".frontier").exists())

    def test_positional_slug_filter(self) -> None:
        self.plan("alpha_plan", TODO)
        self.plan("beta_plan", DONE)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = plan_engine.main(["plan-status", "--json", "alpha"], root=self.root)
        self.assertEqual(code, 0)
        out = json.loads(buf.getvalue())
        self.assertEqual([p["slug"] for p in out["plans"]], ["alpha_plan"])

    def test_archived_plan_resolves_through_ledger_path(self) -> None:
        arch = self.root / ".TODO" / "archive"
        arch.mkdir()
        (arch / "old.md").write_bytes(DONE.encode("utf-8"))
        self.ledger("old", "completed")  # ledger still says .TODO/old.md
        row = self.rows()["old"]
        self.assertEqual(row["state"], "completed")
        self.assertEqual(row["drift"], [])


@needs_git
class TestLedgerLag(RepoCase):
    def lag(self) -> list[str]:
        return ps.collect_rows(self.root)[0]["drift"]

    def setUp(self) -> None:
        super().setUp()
        write(self.root, ".TODO/p.md", "# P\n\n## Milestone 1: A\n- [ ] a\n\n## Milestone 2: B\n- [ ] b\n")
        write(self.root, ".frontier/plans/p/state.json", json.dumps({"slug": "p", "status": "in_progress", "plan_path": ".TODO/p.md"}))

    def work(self, name: str, message: str) -> None:
        write(self.root, name, name)
        commit(self.root, message)

    def test_commits_without_advance_are_lag(self) -> None:
        self.work("one", "feat: one\n\nPlan-Milestone: p#1")
        self.work("two", "feat: two\n\nPlan-Milestone: p#2")
        self.assertEqual(self.lag(), ["ledger_lag:2"])

    def test_rewritten_or_repeated_milestone_counts_once(self) -> None:
        self.work("one", "feat: one\n\nPlan-Milestone: p#1")
        git(self.root, "commit", "-q", "--amend", "-m", "feat: reworded\n\nPlan-Milestone: p#1")
        self.work("more", "fix: more\n\nPlan-Milestone: p#1")
        self.assertEqual(self.lag(), ["ledger_lag:1"])


if __name__ == "__main__":
    unittest.main()
