"""Migration survival: clone a repo, drop ``.frontier/``, run ``status``; states and learn queue must match."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import plan_ledger_export as le  # noqa: E402

PLAN_MD = "# P\n\n## Milestone 1: A\n\n- [x] **a.py**: x\n\n## Milestone 2: B\n\n- [ ] **b.py**: y\n\n## Outcome\n\nhand written\n"
STATE = {"slug": "p", "title": "P", "plan_path": ".TODO/p.md", "status": "in_progress", "active_milestone_index": 2, "total_milestones": 2,
         "milestones": [{"index": 1, "title": "A", "total_tasks": 1, "completed_tasks": 1, "status": "completed", "commit_sha": "abc1234"},
                        {"index": 2, "title": "B", "total_tasks": 1, "completed_tasks": 0, "status": "active", "commit_sha": ""}]}
RETRO = [{"milestone_index": 1, "went_well": ["ok"], "learn_candidates": ["lesson"], "tool_gaps": ["gap"],
          "skill_learn_candidates": [], "token_efficiency_grade": "A", "retries": 0}]


def git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, capture_output=True, text=True, check=True)


class MigrationTests(unittest.TestCase):
    def setUp(self) -> None:
        base = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, base, True)
        self.src, self.dst = base / "src", base / "clone"
        (self.src / ".TODO").mkdir(parents=True)
        (self.src / ".TODO" / "p.md").write_text(PLAN_MD, encoding="utf-8")
        pdir = self.src / ".frontier" / "plans" / "p"
        pdir.mkdir(parents=True)
        (pdir / "state.json").write_text(json.dumps(STATE), encoding="utf-8")
        (pdir / "retrospectives.json").write_text(json.dumps(RETRO), encoding="utf-8")
        le.export_plan(self.src, "p")
        git(self.src, "init", "-q")
        git(self.src, "add", ".TODO")
        git(self.src, "commit", "-qm", "feat(p): [M1/2] first")
        git(base, "clone", "-q", str(self.src), str(self.dst))

    def test_clone_without_frontier_hydrates_same_state(self) -> None:
        self.assertFalse((self.dst / ".frontier").exists())
        engine = SCRIPTS_DIR / "plan_engine.py"
        res = subprocess.run([sys.executable, str(engine), "status", "p"], cwd=self.dst, capture_output=True, text=True)
        self.assertIn("Milestone 2", res.stdout, res.stdout + res.stderr)
        want, got = le.build_plan_doc(self.src, "p"), le.build_plan_doc(self.dst, "p")
        self.assertIsNotNone(got)
        self.assertEqual({k: v["status"] for k, v in got["milestones"].items()}, {k: v["status"] for k, v in want["milestones"].items()})
        self.assertEqual(got["learn"], want["learn"])

    def test_outcome_render_and_staleness(self) -> None:
        doc = json.loads((self.src / ".TODO" / "ledger" / "p.json").read_text(encoding="utf-8"))
        plan = self.src / ".TODO" / "p.md"
        self.assertTrue(le.apply_outcome(plan, doc))
        self.assertFalse(le.apply_outcome(plan, doc))
        self.assertEqual(le.stale_exports(self.src), [])
        plan.write_text(plan.read_text(encoding="utf-8").replace("1/2 milestones", "0/2 milestones"), encoding="utf-8")
        self.assertTrue(any("Outcome stale" in s for s in le.stale_exports(self.src)))

    def test_backfill_from_subjects(self) -> None:
        got = le.backfill_from_git(self.src, 8)
        self.assertEqual(got, {"p#1": {"title": "A", "status": "completed", "source": "git-subject"}})


if __name__ == "__main__":
    unittest.main()
