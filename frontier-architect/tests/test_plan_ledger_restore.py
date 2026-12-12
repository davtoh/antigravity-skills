"""Tests for ledger hydrate (fresh clone) and Plan-Milestone SHA resolution."""

import contextlib
import io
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

import plan_commit_resolve as cr  # noqa: E402
import plan_ledger_export as le  # noqa: E402

DOC = {
    "schema": 1, "slug": "p", "title": "P", "plan_path": ".TODO/p.md", "status": "in_progress",
    "milestones": {"p#1": {"title": "A", "status": "completed", "total_tasks": 2, "completed_tasks": 2},
                   "p#2": {"title": "B", "status": "active", "total_tasks": 1, "completed_tasks": 0}},
    "retrospectives": {"p#1": {"milestone_index": 1, "went_well": ["ok"]}},
    "learn": {"project": [], "skill": [], "tool_gaps": []},
}


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=True).stdout.strip()


class HydrateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.root, True)
        (self.root / ".TODO" / "ledger").mkdir(parents=True)
        (self.root / ".TODO" / "ledger" / "p.json").write_text(json.dumps(DOC), encoding="utf-8")
        self.state = self.root / ".frontier" / "plans" / "p" / "state.json"

    def test_hydrates_missing_ledger(self) -> None:
        self.assertEqual(le.hydrate_missing(self.root), ["p"])
        st = json.loads(self.state.read_text(encoding="utf-8"))
        self.assertEqual((st["active_milestone_index"], st["total_milestones"], st["milestones"][0]["status"]), (2, 2, "completed"))
        retros = json.loads(self.state.with_name("retrospectives.json").read_text(encoding="utf-8"))
        self.assertEqual(retros[0]["milestone_index"], 1)

    def test_never_overwrites_existing(self) -> None:
        self.state.parent.mkdir(parents=True)
        self.state.write_text('{"slug": "p", "milestones": []}', encoding="utf-8")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(le.hydrate_missing(self.root), [])
        self.assertEqual(self.state.read_text(encoding="utf-8"), '{"slug": "p", "milestones": []}')

    def test_malformed_export_skipped(self) -> None:
        (self.root / ".TODO" / "ledger" / "p.json").write_text("{nope", encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(le.hydrate_missing(self.root), [])
        self.assertFalse(self.state.exists())


class ResolveShaTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.root, True)
        git(self.root, "init", "-q", "-b", "main")
        git(self.root, "config", "user.email", "t@example.com")
        git(self.root, "config", "user.name", "t")
        git(self.root, "config", "commit.gpgsign", "false")

    def commit(self, name: str, msg: str) -> None:
        (self.root / name).write_text(name, encoding="utf-8")
        git(self.root, "add", name)
        git(self.root, "commit", "-q", "-m", msg)

    def test_sha_survives_amend_and_rebase(self) -> None:
        self.commit("a", "base")
        self.commit("m1", "feat: m1\n\nPlan-Milestone: p#1")
        before = cr.resolve_sha(self.root, "p", 1)
        git(self.root, "commit", "-q", "--amend", "-m", "feat: m1 reworded\n\nPlan-Milestone: p#1")
        after = cr.resolve_sha(self.root, "p", 1)
        self.assertEqual(after, git(self.root, "rev-parse", "--short", "HEAD"))
        self.assertNotEqual(before, after)

    def test_prefix_index_not_confused(self) -> None:
        self.commit("m10", "feat: m10\n\nPlan-Milestone: p#10")
        self.assertEqual(cr.resolve_sha(self.root, "p", 1), "unresolved")

    def test_squash_without_trailer_is_unresolved(self) -> None:
        self.commit("a", "feat: squashed (#12)")
        self.assertEqual(cr.resolve_sha(self.root, "p", 1), "unresolved")


if __name__ == "__main__":
    unittest.main()
