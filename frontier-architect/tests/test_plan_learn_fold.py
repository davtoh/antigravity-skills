"""Tests for plan_learn_fold: fold learning proposals into the ledger, archive, idempotent."""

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


if __name__ == "__main__":
    unittest.main()
