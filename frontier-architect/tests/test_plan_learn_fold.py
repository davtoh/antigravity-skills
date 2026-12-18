"""Tests for plan_learn_fold: fold learning proposals into the ledger, archive, idempotent."""

import contextlib
import io
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import plan_learn_fold as plf  # noqa: E402

PROPOSAL = "# Learning Proposal: Demo\n\n## Decisions for the user\n1. Use python3?\n2. Promote glob rule?\n"


class FoldTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve()
        (self.root / ".TODO").mkdir()
        (self.root / ".TODO" / "learning_proposal_demo.md").write_text(PROPOSAL, encoding="utf-8")

    def test_fold_archives_and_records(self) -> None:
        self.assertEqual(plf.fold_learning_proposals(self.root), ["learning_proposal_demo"])
        self.assertFalse((self.root / ".TODO" / "learning_proposal_demo.md").exists())
        self.assertTrue((self.root / ".TODO" / "archive" / "learning_proposal_demo.md").is_file())
        ledger = (self.root / ".frontier" / "learn_folded.md").read_text(encoding="utf-8")
        self.assertIn("Use python3?", ledger)

    def test_second_run_adds_nothing(self) -> None:
        plf.fold_learning_proposals(self.root)
        ledger_p = self.root / ".frontier" / "learn_folded.md"
        before = ledger_p.read_text(encoding="utf-8")
        (self.root / ".TODO" / "learning_proposal_demo.md").write_text(PROPOSAL, encoding="utf-8")
        self.assertEqual(plf.fold_learning_proposals(self.root), [])
        self.assertEqual(ledger_p.read_text(encoding="utf-8"), before)
        self.assertFalse((self.root / ".TODO" / "learning_proposal_demo.md").exists())

    def test_queue_lines(self) -> None:
        self.assertEqual(plf.folded_queue_lines(self.root), [])
        plf.fold_learning_proposals(self.root)
        self.assertIn("## Folded Learning Proposals", plf.folded_queue_lines(self.root))


@unittest.skipUnless(shutil.which("git"), "git not installed")
class FoldGitTests(unittest.TestCase):
    """The archived file is the only shared record, so git must see the move as a rename."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve()
        todo = self.root / ".TODO"
        todo.mkdir()
        (todo / "learning_proposal_demo.md").write_text(PROPOSAL, encoding="utf-8")
        self._git("init", "-q")
        for key, val in (("user.name", "t"), ("user.email", "t@example.com"), ("commit.gpgsign", "false"),
                         ("core.excludesFile", ""), ("core.hooksPath", "no-hooks")):
            self._git("config", key, val)

    def _git(self, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True, text=True).stdout

    def _fold_after_commit(self, gitignore: str) -> tuple[str, str]:
        """Commit the proposal, fold it, stage ``.TODO``; return (stderr, staged name-status)."""
        (self.root / ".TODO" / ".gitignore").write_text(gitignore, encoding="utf-8")
        self._git("add", ".TODO")
        self._git("commit", "-qm", "seed")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            plf.fold_learning_proposals(self.root)
        self._git("add", "-A", ".TODO")
        return err.getvalue(), self._git("diff", "--cached", "-M", "--name-status")

    def test_tracked_proposal_archives_as_rename(self) -> None:
        err, status = self._fold_after_commit("/*\n!*.md\n!archive/\narchive/*\n!archive/*.md\n")
        self.assertEqual(err, "")
        self.assertEqual(status.split(), ["R100", ".TODO/learning_proposal_demo.md", ".TODO/archive/learning_proposal_demo.md"])

    def test_ignored_archive_warns(self) -> None:
        err, status = self._fold_after_commit("/*\n!*.md\n")
        self.assertIn("git ignores 1 archived proposal(s)", err)
        self.assertEqual(status.split(), ["D", ".TODO/learning_proposal_demo.md"])
        self.assertTrue((self.root / ".TODO" / "archive" / "learning_proposal_demo.md").is_file())


if __name__ == "__main__":
    unittest.main()
