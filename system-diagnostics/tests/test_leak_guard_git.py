#!/usr/bin/env python3
"""``leak-scan`` git modes (all files, staged, pending, range, messages), the ``ci --checks`` step and the commit-hint refusal.

Every fixture is a made-up word; the private term must never appear in any output.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

_TESTS_DIR = str(Path(__file__).resolve().parent)
if _TESTS_DIR not in sys.path:
    sys.path.insert(0, _TESTS_DIR)

from _regress_fixtures import RepoCase, commit, git, needs_git, write
import commit_hint
import leak_guard
import leak_scan
import mini_ci_checks

TERM = "zorblax"
ENV = {leak_guard.ENV_VAR: TERM}
REPO = Path(__file__).resolve().parents[2]


def parse(*argv: str) -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    leak_scan.register_parser(parser.add_subparsers())
    return parser.parse_args(["leak-scan", *argv])


class AddedLines(RepoCase):
    def test_line_numbers_follow_each_hunk_and_plus_lines_in_content(self) -> None:
        diff = ("diff --git a/x.md b/x.md\n--- a/x.md\n+++ b/x.md\n@@ -1,0 +2,2 @@\n+one\n++++ two\n"
                "@@ -9 +10 @@\n-old\n+ten\ndiff --git a/gone.md b/gone.md\n--- a/gone.md\n+++ /dev/null\n@@ -1 +0,0 @@\n-x\n")
        self.assertEqual(list(leak_scan.added_lines(diff)), [("x.md:2", "one"), ("x.md:3", "+++ two"), ("x.md:10", "ten")])

    def test_combined_diff_keeps_only_lines_new_against_every_parent(self) -> None:
        diff = ("diff --combined x.md\nindex 1,2..3\n--- a/x.md\n+++ b/x.md\n@@@ -2,1 -2,1 +2,3 @@@\n- ours\n -theirs\n"
                "+ from two\n++both\n +from one\n@@@ -9,0 -9,0 +11,1 @@@\n++last\n")
        self.assertEqual(list(leak_scan.added_lines(diff, 2)), [("x.md:3", "both"), ("x.md:11", "last")])


class ScanCase(RepoCase):
    """A repo with one base commit and ``leak-scan`` run in process."""

    def setUp(self) -> None:
        super().setUp()
        write(self.root, "README.md", "intro\n")
        self.base = commit(self.root, "base")

    def _scan(self, *argv: str, stdin: str = "") -> tuple[int, str]:
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, ENV), redirect_stdout(out), redirect_stderr(err), \
                mock.patch("sys.stdin", io.StringIO(stdin)):
            code = leak_scan.cmd_leak_scan(parse("--root", str(self.root), *argv))
        text = out.getvalue() + err.getvalue()
        self.assertNotIn(TERM, text)
        return code, text


@needs_git
class Modes(ScanCase):
    def test_all_files_scans_tracked_text_and_paths_only(self) -> None:
        write(self.root, f"docs/{TERM}.md", "fine\n")
        write(self.root, "docs/a.md", f"one\nthe {TERM} page\n")
        commit(self.root)
        write(self.root, "untracked.md", f"{TERM}\n")
        code, out = self._scan("--all-files")
        self.assertEqual(code, 1)
        self.assertIn("docs/a.md:2  rule FRONTIER_PRIVATE_TERMS#1", out)
        self.assertIn("(path)", out)
        self.assertNotIn("untracked.md", out)

    def test_staged_reports_only_added_index_lines(self) -> None:
        write(self.root, "README.md", f"intro\nnew {TERM}\n")
        self.assertEqual(self._scan("--staged")[0], 0)
        git(self.root, "add", "README.md")
        code, out = self._scan("--staged")
        self.assertEqual(code, 1)
        self.assertIn("README.md:2", out)

    def test_staged_and_pending_flag_leaking_filenames(self) -> None:
        name = f"docs/{TERM}.md"
        write(self.root, name, "clean\n")
        git(self.root, "add", name)
        code, out = self._scan("--staged")
        self.assertEqual(code, 1)
        self.assertIn("(path)", out)
        code, out = self._scan("--pending")
        self.assertEqual(code, 1)
        self.assertIn("(path)", out)

    def test_net_rejects_single_revision_range(self) -> None:
        code, out = self._scan("--range", self.base, "--net")
        self.assertEqual(code, 2)
        self.assertIn("requires a range", out)

    def test_pending_covers_unstaged_and_untracked_files(self) -> None:
        write(self.root, "new.md", f"{TERM}\n")
        code, out = self._scan("--pending", "--json")
        self.assertEqual(code, 1)
        self.assertEqual([h["where"] for h in json.loads(out)["hits"]], ["new.md:1"])

    def test_range_checks_diff_and_commit_messages(self) -> None:
        write(self.root, "a.md", f"{TERM}\n")
        sha = commit(self.root, f"feat: add the {TERM} page\n\nbody line\nmore {TERM}")
        code, out = self._scan("--range", f"{self.base}..HEAD")
        self.assertEqual(code, 1)
        for where in (f"commit:{sha[:12]} a.md:1", f"commit:{sha[:12]} subject", f"commit:{sha[:12]} body:4"):
            self.assertIn(where, out)
        code, out = self._scan("--range", f"{self.base}..HEAD", "--messages")
        self.assertNotIn("a.md:1", out)
        self.assertIn("subject", out)

    def test_range_sees_a_line_that_a_later_commit_removes_but_net_does_not(self) -> None:
        write(self.root, "a.md", f"keep\nleaky {TERM}\n")
        first = commit(self.root, "feat: add page")
        write(self.root, "a.md", "keep\n")
        commit(self.root, "fix: scrub page")
        code, out = self._scan("--range", f"{self.base}..HEAD")
        self.assertEqual(code, 1)
        self.assertIn(f"commit:{first[:12]} a.md:2", out)
        code, out = self._scan("--range", f"{self.base}..HEAD", "--net")
        self.assertEqual(code, 0)
        self.assertIn("clean", out)

    def test_drafted_message_from_stdin(self) -> None:
        code, out = self._scan("--staged", "--message-file", "-", stdin=f"fix: {TERM}\n")
        self.assertEqual(code, 1)
        self.assertIn("commit message:1", out)

    def test_usage_and_git_errors_exit_2(self) -> None:
        self.assertEqual(self._scan("--messages")[0], 2)
        self.assertEqual(self._scan("--range", "nope..HEAD")[0], 2)

    def test_clean_run_says_which_rules_applied(self) -> None:
        code, out = self._scan()
        self.assertEqual(code, 0)
        self.assertIn("clean", out)


@needs_git
class MergeCommits(ScanCase):
    def _merge(self, side_text: str, main_text: str, resolved: str | None, msg: str = "merge side") -> tuple[str, str]:
        """``a.md`` on two branches, merged (``resolved`` replaces the result); returns ``(side sha, merge sha)``."""
        git(self.root, "checkout", "-q", "-b", "side")
        write(self.root, "a.md", side_text)
        side = commit(self.root, "side")
        git(self.root, "checkout", "-q", "main")
        write(self.root, "main.md", main_text)
        commit(self.root, "main work")
        git(self.root, "merge", "-q", "--no-ff", "--no-commit", "side")
        if resolved is not None:
            write(self.root, "a.md", resolved)
        return side, commit(self.root, msg)

    def _hits(self) -> list[str]:
        out = self._scan("--range", f"{self.base}..HEAD", "--json")[1]
        return [h["where"] for h in json.loads(out)["hits"]]

    def test_a_term_added_only_in_a_merge_is_reported_once(self) -> None:
        _, merge = self._merge("one\ntwo\n", "x\n", f"one\ntwo\nresolved {TERM}\n")
        self.assertEqual(self._hits(), [f"commit:{merge[:12]} a.md:3"])

    def test_a_clean_merge_reports_nothing_new(self) -> None:
        side, _ = self._merge(f"one\n{TERM}\n", "x\n", None)
        self.assertEqual(self._hits(), [f"commit:{side[:12]} a.md:2"])

    def test_a_parent_line_that_the_merge_moves_is_not_reported_again(self) -> None:
        side, _ = self._merge(f"one\n{TERM}\n", "x\n", "one\n")
        write(self.root, "moved.md", f"new\n{TERM}\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "--amend", "--no-edit")
        self.assertEqual(self._hits(), [f"commit:{side[:12]} a.md:2"])

    def test_a_term_in_a_merge_message_or_identity_is_reported(self) -> None:
        _, merge = self._merge("one\n", "x\n", None, f"merge the {TERM} branch")
        self.assertEqual(self._hits(), [f"commit:{merge[:12]} subject"])
        git(self.root, "commit", "-q", "--amend", "-m", "merge", f"--author={TERM} <z@example.test>")
        self.assertEqual(self._hits(), [f"commit:{git(self.root, 'rev-parse', 'HEAD')[:12]} author"])


@needs_git
class CommitHintRefusal(RepoCase):
    def _run(self, as_json: bool = False) -> tuple[int, str]:
        ns = argparse.Namespace(root=str(self.root), plan=None, title="add page", verify="x", json=as_json, no_regress=True)
        out = io.StringIO()
        with mock.patch.dict(os.environ, ENV), redirect_stdout(out), redirect_stderr(io.StringIO()), \
                mock.patch.object(commit_hint, "push_status", return_value={}), mock.patch.object(commit_hint, "render", return_value=[]):
            code = commit_hint.cmd_commit_hint(ns)
        self.assertNotIn(TERM, out.getvalue())
        return code, out.getvalue()

    def test_leak_in_pending_changes_refuses_and_prints_no_message(self) -> None:
        write(self.root, "page.md", f"the {TERM} page\n")
        code, out = self._run()
        self.assertEqual(code, 3)
        self.assertIn("REFUSED", out)
        self.assertNotIn("git commit", out)
        code, out = self._run(as_json=True)
        self.assertEqual((code, json.loads(out)["refused"]), (3, "leak-scan"))

    def test_leak_in_drafted_title_refuses(self) -> None:
        write(self.root, "page.md", "neutral\n")
        ns = argparse.Namespace(root=str(self.root), plan=None, title=f"add {TERM}", verify="x", json=False, no_regress=True)
        with mock.patch.dict(os.environ, ENV), redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()):
            self.assertEqual(commit_hint.cmd_commit_hint(ns), 3)
        self.assertIn("commit message:1", out.getvalue())

    def test_clean_changes_still_print_the_hint(self) -> None:
        write(self.root, "page.md", "neutral\n")
        code, out = self._run()
        self.assertEqual(code, 0)
        self.assertRegex(out, r"commit: (?:diagnose\.py )?commit-hint --commit ")
        self.assertNotIn("<<'EOF'", out)

    def test_tool_error_reports_fix_guidance_not_placeholders(self) -> None:
        write(self.root, "page.md", "neutral\n")
        with mock.patch.object(commit_hint.leak_scan, "gate", return_value=([], "bad regex")):
            code, out = self._run()
        self.assertEqual(code, 3)
        self.assertIn("could not run (bad regex)", out)
        self.assertIn("Fix the leak-scan error", out)
        self.assertNotIn("Replace them with neutral placeholders", out)


class CiChecksStep(RepoCase):
    def test_checks_tier_runs_leak_scan_on_tracked_files(self) -> None:
        args = argparse.Namespace(tests=None, skip_lint=False, checks=True, base=None)
        with mock.patch.object(mini_ci_checks.regress_refs, "resolve_refs", return_value={}):
            checks, _ = mini_ci_checks.build_fast_plan(REPO, "py", {}, args)
        self.assertIn(["py", "system-diagnostics/scripts/diagnose.py", "leak-scan", "--root", ".", "--all-files"], checks)
        self.assertEqual(mini_ci_checks.leak_step(self.root, "py"), [])

    def test_leak_step_adds_pending_when_dirty(self) -> None:
        write(self.root, "system-diagnostics/scripts/diagnose.py", "")
        with mock.patch.object(mini_ci_checks, "_has_pending", return_value=True):
            steps = mini_ci_checks.leak_step(self.root, "py")
        self.assertEqual(steps, [
            ["py", "system-diagnostics/scripts/diagnose.py", "leak-scan", "--root", ".", "--all-files"],
            ["py", "system-diagnostics/scripts/diagnose.py", "leak-scan", "--root", ".", "--pending"],
        ])
        with mock.patch.object(mini_ci_checks, "_has_pending", return_value=False):
            self.assertEqual(len(mini_ci_checks.leak_step(self.root, "py")), 1)
