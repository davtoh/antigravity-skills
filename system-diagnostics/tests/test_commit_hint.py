#!/usr/bin/env python3
"""Tests for ``commit_hint`` (``diagnose.py commit-hint``): parsing, inference, and real-git CLI behaviour."""

import argparse
import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import commit_hint as ch  # noqa: E402


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


class TestParseAndInfer(unittest.TestCase):
    def test_parse_skips_ignored_and_rename_origin(self) -> None:
        raw = " M a/x.py\0?? .frontier/q.md\0R  new.py\0old.py\0?? .TODO/p.md\0"
        self.assertEqual(ch.parse_porcelain_z(raw), [(" M", "a/x.py"), ("R ", "new.py"), ("??", ".TODO/p.md")])

    def test_type_inference(self) -> None:
        self.assertEqual(ch.infer_type_scope([(" M", "s/tests/test_a.py")])[0], "test")
        self.assertEqual(ch.infer_type_scope([(" M", "AGENTS.md"), ("??", ".TODO/x.md")])[0], "docs")
        self.assertEqual(ch.infer_type_scope([("??", "s/scripts/new.py")])[0], "feat")
        self.assertEqual(ch.infer_type_scope([(" M", "s/scripts/a.py"), (" M", "s/tests/test_a.py")]), ("fix", "s"))

    def test_build_hint_uses_plan_title_and_verify(self) -> None:
        hint = ch.build_message([(" M", "s/a.py"), ("??", ".TODO/my_plan.md")], title="do it", verify="pytest -q")
        self.assertIn("(s): [my_plan] do it", hint.splitlines()[0])
        self.assertEqual(hint.splitlines()[1:], ["", "Verification: pytest -q"])

    def test_why_is_the_only_body_text(self) -> None:
        msg = ch.build_message([(" M", "s/a.py")], title="do it", verify="v", why="The old path broke on zsh.")
        self.assertEqual(msg, "fix(s): do it\n\nThe old path broke on zsh.\n\nVerification: v")


# The change list of commit 9ae2708, whose hint named a deleted proposal as its plan.
ARCHIVE_COMMIT = [
    (" D", ".TODO/learning_proposal_ledger_overwrite.md"), (" D", ".TODO/learning_proposal_plan_layout_marking.md"),
    (" M", ".TODO/ledger/_global.json"), (" M", ".TODO/ledger/followups_backlog.json"),
    (" M", ".TODO/followups_backlog.md"), ("??", ".TODO/ledger/hardening_backlog.json"), ("??", ".TODO/hardening_backlog.md"),
]


class TestPlanChoice(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def _active(self, slug: str) -> None:
        (self.root / ".frontier" / "plans" / slug).mkdir(parents=True)
        (self.root / ".frontier" / "state.json").write_text(json.dumps({"active_plan_slug": slug}), encoding="utf-8")
        (self.root / ".frontier" / "plans" / slug / "state.json").write_text(
            json.dumps({"slug": slug, "active_milestone_index": 1}), encoding="utf-8")

    def test_several_plans_without_an_active_one_name_no_plan(self) -> None:
        msg = ch.build_message(ARCHIVE_COMMIT, verify="v", root=self.root)
        self.assertEqual(msg.splitlines()[0], "docs(plans): " + ch._TITLE_PLACEHOLDER)
        self.assertNotIn("learning_proposal", msg)

    def test_active_plan_wins_among_several(self) -> None:
        self._active("hardening_backlog")
        msg = ch.build_message(ARCHIVE_COMMIT, title="t", verify="v", root=self.root)
        self.assertEqual(msg.splitlines()[0], "docs(hardening_backlog): t")

    def test_active_plan_outside_the_diff_is_ignored(self) -> None:
        self._active("unrelated_plan")
        self.assertEqual(ch._plan_ref(ARCHIVE_COMMIT, None, self.root), "n/a")

    def test_deleted_archived_and_proposal_files_are_never_the_plan(self) -> None:
        changes = [("D ", ".TODO/gone.md"), ("R ", ".TODO/archive/old.md"), ("??", ".TODO/learning_proposal_x.md"), (" M", ".TODO/real.md")]
        self.assertEqual(ch._plan_ref(changes, None, self.root), ".TODO/real.md")
        self.assertEqual(ch._plan_ref(changes[:3], None, self.root), "n/a")

    def test_registering_a_plan_claims_no_milestone(self) -> None:
        self._active("new_plan")
        msg = ch.build_message([("??", ".TODO/new_plan.md"), ("??", ".TODO/ledger/new_plan.json")], title="register", verify="v", root=self.root)
        self.assertEqual(msg, "docs(new_plan): register\n\nVerification: v")

    def test_plan_files_do_not_decide_type_or_scope_of_code(self) -> None:
        changes = [(" M", "s/a.py"), ("??", ".TODO/p.md"), ("??", ".TODO/ledger/p.json"), (" M", ".TODO/ledger/_global.json")]
        self.assertEqual(ch.build_message(changes, title="t", verify="v", root=self.root).splitlines()[0], "fix(s): [p] t")


class TestCliWithGit(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        _git(self.root, "init", "-q")

    def _run(self, **kw: object) -> tuple[int, str]:
        ns = argparse.Namespace(**{"root": str(self.root), "plan": None, "title": None, "verify": None, "json": False, **kw})
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = ch.cmd_commit_hint(ns)
        return code, buf.getvalue()

    def test_clean_tree_returns_1(self) -> None:
        self.assertEqual(self._run()[0], 1)

    def test_no_plan_title_asks_for_title_instead_of_file_names(self) -> None:
        (self.root / "pkg").mkdir()
        (self.root / "pkg" / "m.py").write_text("x = 1\n", encoding="utf-8")
        code, out = self._run()
        self.assertEqual(code, 2)
        self.assertIn("--title", out)
        self.assertNotIn("update m", out)

    def test_dirty_tree_prints_hint_and_does_not_stage_or_commit(self) -> None:
        (self.root / "pkg").mkdir()
        (self.root / "pkg" / "m.py").write_text("x = 1\n", encoding="utf-8")
        ns = argparse.Namespace(root=str(self.root), plan=None, title="t", verify=None, json=False)
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = ch.cmd_commit_hint(ns)
        out = buf.getvalue()
        self.assertEqual(code, 0)
        subject, blank, opener, first = out.splitlines()[:4]
        self.assertEqual((blank, opener), ("", "git commit -F - <<'EOF'"))
        self.assertEqual(subject, first)
        self.assertTrue(out.rstrip().endswith("\nEOF"))
        self.assertNotIn("<imperative description>", out)
        self.assertNotIn("<exact command run>", out)
        self.assertIn("feat(pkg): t", out)
        self.assertNotIn("pkg/m.py", out)
        status = subprocess.run(["git", "status", "--porcelain"], cwd=self.root, capture_output=True, text=True).stdout
        self.assertTrue(status.startswith("??"))

    def test_zero_input_infers_title_from_plan_and_verify_from_tests_dir(self) -> None:
        (self.root / ".TODO").mkdir()
        (self.root / ".TODO" / "p.md").write_text("# My Plan: Fix (it)\n", encoding="utf-8")
        (self.root / "s" / "tests").mkdir(parents=True)
        (self.root / "s" / "a.py").write_text("x = 1\n", encoding="utf-8")
        code, out = self._run(message_only=True, copy=False)
        self.assertEqual(code, 0)
        self.assertIn("[p] my plan fix it", out.splitlines()[0])
        self.assertIn('Verification: python -m unittest discover -s s/tests -p "test_*.py"', out)
        self.assertNotIn("git commit", out)

    def test_copy_puts_only_the_message_on_the_clipboard(self) -> None:
        import pr_description
        (self.root / "s").mkdir()
        (self.root / "s" / "a.py").write_text("x = 1\n", encoding="utf-8")
        for message_only in (False, True):
            with self.subTest(message_only=message_only), mock.patch.object(pr_description, "copy_to_clipboard", return_value=True) as clip, \
                    redirect_stderr(io.StringIO()):
                code, out = self._run(title="t", verify="v", copy=True, message_only=message_only, no_regress=True)
            self.assertEqual(code, 0)
            copied = clip.call_args.args[0]
            self.assertEqual(copied, "feat(s): t\n\nVerification: v")
            self.assertNotIn("git commit", copied)
            self.assertNotIn("EOF", copied)

    def test_long_plan_title_is_cut_at_its_colon(self) -> None:
        (self.root / ".TODO").mkdir()
        (self.root / ".TODO" / "p.md").write_text("# Shared Results: one source per fact, honest commit hints, retros that learn\n", encoding="utf-8")
        self.assertEqual(self._run(message_only=True)[1].splitlines()[0], "docs(p): shared results")

    def test_next_step_points_at_continue_for_plans_and_registration_otherwise(self) -> None:
        self.assertIn("/frontier-architect continue my_plan", ch.next_step(".TODO/my_plan.md"))
        self.assertIn("plan_engine.py status my_plan", ch.next_step(".TODO/my_plan.md"))
        self.assertIn("no plan covers this work", ch.next_step("n/a"))
        self.assertIn("retrospective", ch.next_step("n/a"))

    def test_not_a_repo_returns_2(self) -> None:
        other = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(lambda: other.rmdir())
        ns = argparse.Namespace(root=str(other), plan=None, title=None, verify=None, json=False)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(ch.cmd_commit_hint(ns), 2)


if __name__ == "__main__":
    unittest.main()
