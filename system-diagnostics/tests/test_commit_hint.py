#!/usr/bin/env python3
"""Tests for ``commit_hint`` (``diagnose.py commit-hint``): parsing, inference, and real-git CLI behaviour."""

import argparse
import io
import json
import os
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

import commit_audience as audience  # noqa: E402
import commit_hint as ch  # noqa: E402

TESTS_DIR = str(Path(__file__).resolve().parent)
if TESTS_DIR not in sys.path:
    sys.path.insert(0, TESTS_DIR)
from _regress_fixtures import RepoCase, commit, git, needs_git, write  # noqa: E402


class _Tty(io.StringIO):
    def isatty(self) -> bool:
        return True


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

    def test_a_type_in_the_title_is_not_doubled(self) -> None:
        for title in ("fix: do it", "docs(other-skill): do it", "Feat!: do it"):
            self.assertEqual(ch.build_message([(" M", "s/a.py")], title=title).splitlines()[0], "fix(s): do it", title)
        for title in ("leak-scan: do it", "fix the build: again"):
            self.assertEqual(ch.build_message([(" M", "s/a.py")], title=title).splitlines()[0], f"fix(s): {title}")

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
        buf, err = io.StringIO(), io.StringIO()
        with redirect_stdout(buf), redirect_stderr(err), mock.patch.object(ch, "push_status", return_value={}), \
                mock.patch.object(ch, "render", return_value=[]):
            code = ch.cmd_commit_hint(ns)
        self.err = err.getvalue()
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

    def test_agent_layout_names_new_files_and_the_commit_line_without_staging(self) -> None:
        (self.root / "pkg").mkdir()
        (self.root / "pkg" / "m.py").write_text("x = 1\n", encoding="utf-8")
        code, out = self._run(title="t", for_audience="agent", no_regress=True)
        self.assertEqual(code, 0)
        lines = out.strip().splitlines()
        self.assertEqual(lines[:3], ["feat(pkg): t", "", "Verification: not run"])
        self.assertEqual(lines[3:5], ["", "files: 1 (1 new: pkg/m.py)"])
        self.assertRegex(lines[5], r"^commit: (?:diagnose\.py )?commit-hint --commit [0-9a-f]{12}$")
        self.assertEqual(len(lines), 6)
        for banned in ("<<'EOF'", "git commit", "git add", "<imperative description>", "<exact command run>"):
            self.assertNotIn(banned, out)
        status = subprocess.run(["git", "status", "--porcelain"], cwd=self.root, capture_output=True, text=True).stdout
        self.assertTrue(status.startswith("??"))

    def test_zero_input_infers_title_from_plan_and_never_claims_a_guessed_verify(self) -> None:
        (self.root / ".TODO").mkdir()
        (self.root / ".TODO" / "p.md").write_text("# My Plan: Fix (it)\n", encoding="utf-8")
        (self.root / "s" / "tests").mkdir(parents=True)
        (self.root / "s" / "a.py").write_text("x = 1\n", encoding="utf-8")
        code, out = self._run(message_only=True, copy=False, no_regress=True)
        self.assertEqual(code, 0)
        self.assertIn("[p] my plan fix it", out.splitlines()[0])
        self.assertIn("Verification: not run", out)
        self.assertNotIn("unittest", out)
        self.assertIn('suggested: python -m unittest discover -s s/tests -p "test_*.py"', self.err)
        self.assertNotIn("commit:", out)

    def test_json_keeps_suggested_commit_as_the_commit_line(self) -> None:
        (self.root / "s").mkdir()
        (self.root / "s" / "a.py").write_text("x = 1\n", encoding="utf-8")
        code, out = self._run(title="t", verify="v", json=True, no_regress=True)
        data = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(data["suggested_commit"], audience.commit_line(data["id"]))
        self.assertEqual((data["paths"], data["staged"], data["message"]), (["s/a.py"], False, "feat(s): t\n\nVerification: v"))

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

    def test_pty_agent_matrix_never_prompts_and_human_tty_prompts(self) -> None:
        (self.root / "pkg").mkdir()
        (self.root / "pkg" / "m.py").write_text("x = 1\n", encoding="utf-8")
        agent_envs = (
            {"ANTIGRAVITY_AGENT": "1"},
            {"ANTIGRAVITY_CONVERSATION_ID": "conv-123"},
            {"CURSOR_AGENT": "1"},
            {"CODEX_CI": "1"},
            {"CLAUDECODE": "1"},
            {"FRONTIER_AGENT": "1"},
        )
        # Preserve PATH/SystemRoot so Windows subprocesses can locate git.exe.
        base_env = {k: v for k, v in os.environ.items() if k not in (*audience._AGENT_ENV_VARS, "FRONTIER_AGENT")}
        ns = argparse.Namespace(root=str(self.root), plan=None, title="t", verify=None, json=False, no_regress=True, for_audience=None)
        for env in agent_envs:
            out, err = _Tty(), io.StringIO()
            with self.subTest(env=env), mock.patch.dict(os.environ, {**base_env, **env}, clear=True), \
                    mock.patch.object(sys, "stdout", out), mock.patch.object(sys, "stdin", _Tty()), \
                    redirect_stderr(err), mock.patch("builtins.input", side_effect=AssertionError("agent must not prompt")), \
                    mock.patch.object(ch, "push_status", return_value={}), mock.patch.object(ch, "render", return_value=[]):
                self.assertEqual(audience.detect(ns), "agent")
                code = ch.cmd_commit_hint(ns)
            text = out.getvalue()
            self.assertEqual(code, 0, text)
            self.assertIn("files:", text)
            self.assertRegex(text, r"commit: (?:diagnose\.py )?commit-hint --commit [0-9a-f]{12}")
            self.assertNotIn("[y/e/N]", text)
        out, prompts = _Tty(), []
        with mock.patch.dict(os.environ, base_env, clear=True), \
                mock.patch.object(sys, "stdout", out), mock.patch.object(sys, "stdin", _Tty()), \
                redirect_stderr(io.StringIO()), mock.patch("builtins.input", lambda p: prompts.append(p) or "n"), \
                mock.patch.object(ch, "push_status", return_value={}), mock.patch.object(ch, "render", return_value=[]):
            self.assertEqual(audience.detect(ns), "human")
            code = ch.cmd_commit_hint(ns)
        self.assertEqual(code, 0)
        self.assertTrue(prompts and "[y/e/N]" in prompts[0], prompts)
        self.assertIn("Not committed", out.getvalue())

    def test_not_a_repo_returns_2(self) -> None:
        other = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(lambda: other.rmdir())
        ns = argparse.Namespace(root=str(other), plan=None, title=None, verify=None, json=False)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(ch.cmd_commit_hint(ns), 2)


@needs_git
class TestSavedPlanMessage(RepoCase):
    """`--why` / `--verify` edit the message `advance` saved; `--title` or another `--plan` starts a new one."""

    SUBJECT = "feat(my-plan): [M2/3] faster checks"

    def setUp(self) -> None:
        super().setUp()
        write(self.root, "s/a.py", "x = 1\n")
        commit(self.root, "base")
        write(self.root, "s/a.py", "x = 2\n")
        self._save(f"{self.SUBJECT}\n\nold reason\n\nVerification: not run\nPlan-Milestone: my_plan#2")

    def _save(self, message: str) -> None:
        changes, staged = ch.commit_apply.change_set(self.root)
        ch.commit_apply.save(self.root, ch.commit_apply.make_record(self.root, message, changes, staged, ch.commit_apply.PLAN_SOURCE))

    def _hint(self, **kw: object) -> str:
        ns = argparse.Namespace(**{"root": str(self.root), "plan": None, "title": None, "verify": None, "json": False,
                                   "no_regress": True, "message_only": True, **kw})
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()), mock.patch.object(ch, "push_status", return_value={}), \
                mock.patch.object(ch, "render", return_value=[]):
            self.assertEqual(ch.cmd_commit_hint(ns), 0, out.getvalue())
        return out.getvalue().rstrip("\n")

    def test_verify_replaces_only_its_line(self) -> None:
        self.assertEqual(self._hint(verify="pytest -q"), f"{self.SUBJECT}\n\nold reason\n\nVerification: pytest -q\nPlan-Milestone: my_plan#2")

    def test_why_replaces_only_the_reason_and_edits_add_up(self) -> None:
        self._hint(verify="pytest -q")
        want = f"{self.SUBJECT}\n\nnew reason\n\nVerification: pytest -q\nPlan-Milestone: my_plan#2"
        self.assertEqual(self._hint(why="new reason"), want)
        self.assertEqual(self._hint(), want)

    def test_missing_reason_and_verification_are_added(self) -> None:
        self._save(f"{self.SUBJECT}\n\nPlan-Milestone: my_plan#2")
        self.assertEqual(self._hint(why="w", verify="v"), f"{self.SUBJECT}\n\nw\n\nVerification: v\nPlan-Milestone: my_plan#2")
        self._save("docs(my-plan): register the plan")
        self.assertEqual(self._hint(verify="v"), "docs(my-plan): register the plan\n\nVerification: v")

    def test_same_plan_keeps_the_message(self) -> None:
        self.assertIn("Plan-Milestone: my_plan#2", self._hint(plan=".TODO/my_plan.md", verify="v"))

    def test_title_preserves_milestone_tag_and_other_plan_starts_new(self) -> None:
        saved = ch.commit_apply.load(self.root)
        revised = self._hint(title="fix: tighter checks")
        self.assertIn("feat(my-plan): [M2/3] tighter checks", revised)
        self.assertIn("Plan-Milestone: my_plan#2", revised)
        ch.commit_apply.save(self.root, saved)
        self.assertNotIn("Plan-Milestone", self._hint(plan=".TODO/other.md", title="t"))
        ch.commit_apply.save(self.root, saved)
        write(self.root, ".TODO/other.md", "# Other work\n")
        self.assertIn("other work", self._hint(plan=".TODO/other.md"))

    def test_commit_warns_when_plan_milestone_verification_not_run(self) -> None:
        saved = ch.commit_apply.load(self.root)
        git(self.root, "config", "core.hooksPath", str(self.root / ".git" / "hooks"))
        ns = argparse.Namespace(root=str(self.root), plan=None, title=None, verify=None, json=False,
                                commit=saved["id"], trailer=[], no_regress=True)
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = ch.cmd_commit_hint(ns)
        self.assertEqual(code, 0, out.getvalue())
        self.assertIn("WARNING", err.getvalue())
        self.assertIn("Verification: not run", err.getvalue())

    def test_multi_hint_path_scoped_commit_survives_second_hint(self) -> None:
        git(self.root, "config", "core.hooksPath", str(self.root / ".git" / "hooks"))
        id_a = ch.commit_apply.load(self.root)["id"]
        write(self.root, "s/b.py", "b = 2\n")
        git(self.root, "add", "s/b.py")
        ns = argparse.Namespace(root=str(self.root), plan=None, title=None, verify=None, json=False,
                                commit=id_a, trailer=[], no_regress=True)
        with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()):
            code = ch.cmd_commit_hint(ns)
        self.assertEqual(code, 0, out.getvalue())
        self.assertEqual(git(self.root, "show", "--name-only", "--format=", "HEAD"), "s/a.py")
        self.assertEqual(git(self.root, "status", "--porcelain", "--", "s"), "A  s/b.py")


if __name__ == "__main__":
    unittest.main()
