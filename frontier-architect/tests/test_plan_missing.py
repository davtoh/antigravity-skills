#!/usr/bin/env python3
"""Tests for ``plan_missing``: ledger without a plan file, stash lookup, and the hint printed by ``init``."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import plan_missing as pm  # noqa: E402


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *args], cwd=root, check=True, capture_output=True)


class TestMissingPlan(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        _git(self.root, "init", "-q")
        (self.root / ".frontier" / "plans" / "p").mkdir(parents=True)
        (self.root / ".frontier" / "plans" / "p" / "state.json").write_text(json.dumps({"plan_path": ".TODO/p.md"}), encoding="utf-8")
        (self.root / "keep.txt").write_text("x\n", encoding="utf-8")
        _git(self.root, "add", "keep.txt")
        _git(self.root, "commit", "-q", "-m", "init")

    def test_ledger_only_names_the_missing_path(self) -> None:
        msg = pm.missing_plan_message(self.root, "p")
        self.assertIn(".TODO/p.md", msg)
        self.assertIn("No git stash holds it", msg)

    def test_untracked_plan_in_a_stash_is_found(self) -> None:
        (self.root / ".TODO").mkdir()
        (self.root / ".TODO" / "p.md").write_text("# P\n", encoding="utf-8")
        _git(self.root, "stash", "push", "-q", "--include-untracked", "--", ".TODO/p.md")
        msg = pm.missing_plan_message(self.root, "p")
        self.assertIn("stash@{0}", msg)
        self.assertIn("git checkout stash@{0} -- .TODO/p.md", msg)

    def test_existing_or_unknown_plan_gives_no_message(self) -> None:
        self.assertEqual(pm.missing_plan_message(self.root, "unknown"), "")
        (self.root / ".TODO").mkdir()
        (self.root / ".TODO" / "p.md").write_text("# P\n", encoding="utf-8")
        self.assertEqual(pm.missing_plan_message(self.root, "p"), "")

    def test_init_hint_registers_without_claiming_a_milestone(self) -> None:
        hint = pm.init_commit_hint({"slug": "my_plan", "title": "My Plan: Fix (it)"})
        self.assertEqual("docs(my_plan): register my Plan Fix", hint.splitlines()[1])
        self.assertNotIn("<<'EOF'", hint)
        self.assertNotIn("Plan-Milestone", hint)
        self.assertIn("No commit id", hint)  # no root given: nothing to fingerprint


if __name__ == "__main__":
    unittest.main()
