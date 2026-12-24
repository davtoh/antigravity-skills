#!/usr/bin/env python3
"""`ci --checks` / `ci --fast` tiers, and parity between `.github/workflows/ci.yml` and the local run."""

from __future__ import annotations

import argparse
import io
import os
import re
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from _regress_fixtures import RepoCase, commit, git, needs_git, write
import mini_ci
import mini_ci_checks as tiers
import regress_profile

REPO = Path(__file__).resolve().parents[2]
WORKFLOW = REPO / ".github" / "workflows" / "ci.yml"
OK, BAD = [sys.executable, "-c", "pass"], [sys.executable, "-c", "raise SystemExit(3)"]


def outside_regress_audit(case: unittest.TestCase) -> None:
    """`regress-audit` runs this suite with its child variable set, which removes the step under test."""
    patcher = mock.patch.dict(os.environ)
    patcher.start()
    case.addCleanup(patcher.stop)
    os.environ.pop(tiers.REGRESS_CHILD_ENV, None)


def parse(*argv: str) -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    mini_ci.register_parser(parser.add_subparsers())
    return parser.parse_args(["ci", *argv])


def workflow_runs(text: str) -> list[str]:
    """Every `run:` body in a workflow, single line or block, without needing PyYAML."""
    lines, runs, idx = text.splitlines(), [], 0
    while idx < len(lines):
        match = re.match(r"^(\s*)(?:- )?run:\s*(.*)$", lines[idx])
        idx += 1
        if not match:
            continue
        body = match.group(2).strip()
        if body[:1] in ("|", ">"):
            block = []
            while idx < len(lines) and (not lines[idx].strip() or len(lines[idx]) - len(lines[idx].lstrip()) > len(match.group(1))):
                block.append(lines[idx])
                idx += 1
            body = "\n".join(block)
        runs.append(body)
    return runs


def missing_locally(runs: list[str], checks: list[list[str]], suites: list[list[str]]) -> list[str]:
    """Workflow `run:` bodies with no counterpart in the local plan.

    Dependency installs are setup, and the Chrome version print is a report (a local full run prints it too), not checks.
    """
    missing = []
    for body in runs:
        if re.match(r"python -m pip install [^\n;&|]*$", body) or body == "python system-diagnostics/scripts/mini_ci_record.py --chrome":
            continue
        if re.fullmatch(r"python system-diagnostics/scripts/mini_ci_parallel\.py --root \. --all( --jobs \d+)?", body):
            covered = bool(suites)
        elif "\n" in body:
            covered = False  # a script written in the workflow cannot be compared with a local step
        else:
            # Refs differ between GitHub and a local run, so compare the script, subcommand and flags.
            wanted = [t for t in re.sub(r'"[^"]*"', "", body).split()[1:] if t != "HEAD"]
            covered = any(all(token in step for token in wanted) for step in checks)
        if not covered:
            missing.append(body)
    return missing


class TestTiers(unittest.TestCase):
    def test_suite_steps_are_told_apart_from_checks(self) -> None:
        for step in (["py", "-m", "unittest", "discover"], ["py", "-m", "pytest"], ["npm", "test"], ["go", "test", "./..."], ["make", "test"]):
            self.assertTrue(tiers.is_suite_step(step), step)
        for step in (["py", "-m", "ruff", "check", "."], ["ruff", "check", "."], ["py", "manage.py", "check"], ["npm", "run", "lint"], ["py", "tests_report.py"]):
            self.assertFalse(tiers.is_suite_step(step), step)

    def _run(self, checks: list, suites: list) -> tuple[int, str]:
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = tiers.run_steps(checks, suites, Path(tempfile.gettempdir()), None, False)
        return code, buf.getvalue()

    def test_every_check_runs_but_suites_wait_for_green_checks(self) -> None:
        code, out = self._run([BAD, OK], [OK])
        self.assertEqual(code, 3)
        self.assertIn("[2/3]", out)
        self.assertNotIn("[3/3]", out)
        self.assertIn("not started", out)

    def test_checks_side_by_side_all_run_and_print_whole_in_order(self) -> None:
        slow = [sys.executable, "-c", "import time; print('one', flush=True); time.sleep(0.3); print('two')"]
        quick = [sys.executable, "-c", "print('three'); raise SystemExit(3)"]
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = tiers.run_steps([slow, quick, OK], [OK], Path(tempfile.gettempdir()), None, False, jobs=3)
        out = buf.getvalue()
        self.assertEqual(code, 3)
        self.assertEqual([line for line in out.splitlines() if line in ("one", "two", "three")], ["one", "two", "three"])
        self.assertLess(out.index("[1/4]"), out.index("one\n"))
        self.assertLess(out.index("two\n"), out.index("[2/4]"))
        self.assertIn("[3/4]", out)
        self.assertIn("not started", out)

    def test_failed_checks_are_named_on_the_last_line(self) -> None:
        leak = ["py", "s/scripts/diagnose.py", "leak-scan", "--root", "."]
        named = [leak, [*leak, "--pending"], ["py", "s/scripts/line_endings.py", "--root", "."], ["py", "-m", "ruff", "check", "."], ["npm", "run", "lint"]]
        self.assertEqual([tiers.check_name(s) for s in named], ["leak-scan", "leak-scan", "line_endings", "ruff", "npm run lint"])
        root = Path(tempfile.mkdtemp()).resolve()
        for name, code in (("good.py", 0), ("first.py", 3), ("second.py", 1)):
            write(root, name, f"raise SystemExit({code})\n")
        write(root, mini_ci.mini_ci_record.TOOL, "")  # so the run also prints its time
        write(root, ".diagnostics/mini_ci.json", '{"steps": ["{python} first.py", "{python} good.py", "{python} second.py"]}')
        for jobs in ("1", "3"):
            buf = io.StringIO()
            with redirect_stdout(buf):
                self.assertNotEqual(mini_ci.cmd_ci(parse("--root", str(root), "--checks", "--jobs", jobs)), 0)
            self.assertEqual(buf.getvalue().splitlines()[-1], "[mini-ci] FAILED checks: first, second")

    def test_first_failing_suite_stops_the_run(self) -> None:
        code, out = self._run([OK], [BAD, OK])
        self.assertEqual(code, 3)
        self.assertNotIn("[3/3]", out)

    def test_flags_that_would_be_ignored_are_errors(self) -> None:
        for argv in (["--checks", "--linux"], ["--checks", "--tests", "x.py"], ["--linux", "--base", "dev"]):
            with redirect_stderr(io.StringIO()):
                self.assertEqual(mini_ci.cmd_ci(parse(*argv)), 2, argv)

    def test_configured_steps_are_split_but_never_extended(self) -> None:
        config = {"steps": ["{python} lint.py", "{python} -m unittest"]}
        plan = tiers.build_fast_plan(REPO, "py", config, parse())
        self.assertEqual(plan, ([["py", "lint.py"]], [["py", "-m", "unittest"]]))


@needs_git
class TestRegressStep(RepoCase):
    def setUp(self) -> None:
        super().setUp()
        outside_regress_audit(self)
        write(self.root, "system-diagnostics/scripts/diagnose.py", "")

    def _step(self, base: str | None = None) -> tuple[list[list[str]], str]:
        buf = io.StringIO()
        with redirect_stdout(buf):
            steps = tiers.regress_step(self.root, "py", base)
        return steps, buf.getvalue()

    def test_reads_uncommitted_files_against_the_requested_base(self) -> None:
        commit(self.root)
        steps, _ = self._step()
        self.assertIn("--uncommitted", steps[0])
        git(self.root, "branch", "parent")
        self.assertIn("parent", self._step("parent")[0][0])

    def test_missing_default_base_is_unverified_not_a_pass(self) -> None:
        commit(self.root)
        git(self.root, "branch", "-m", "topic")
        steps, out = self._step()
        self.assertEqual(steps, [])
        self.assertIn("UNVERIFIED", out)

    def test_bad_explicit_base_still_runs_so_it_fails(self) -> None:
        commit(self.root)
        self.assertEqual(len(self._step("no-such-ref")[0]), 1)

    def test_no_nested_audit_inside_a_regress_audit(self) -> None:
        commit(self.root)
        with mock.patch.dict(os.environ, {tiers.REGRESS_CHILD_ENV: "1"}):
            self.assertEqual(self._step(), ([], ""))

    def test_repo_without_the_tool_gets_no_step(self) -> None:
        (self.root / "system-diagnostics/scripts/diagnose.py").unlink()
        self.assertEqual(self._step(), ([], ""))


class TestPlanDriftStep(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def test_runs_only_where_plan_engine_and_local_ledgers_exist(self) -> None:
        self.assertEqual(tiers.plan_drift_step(self.root, "py"), [])
        write(self.root, "frontier-architect/scripts/plan_engine.py", "")
        self.assertEqual(tiers.plan_drift_step(self.root, "py"), [])  # GitHub: no git-ignored ledgers
        (self.root / ".frontier" / "plans").mkdir(parents=True)
        step = tiers.plan_drift_step(self.root, "py")
        self.assertEqual(len(step), 1)
        self.assertEqual(step[0][1:3], ["frontier-architect/scripts/plan_engine.py", "plan-doctor"])
        self.assertEqual(step[0][-2:], ["--check", "ledger"])

    def _check(self, plan: str, status: str) -> int:
        write(self.root, ".TODO/p.md", plan)
        write(self.root, ".frontier/plans/p/state.json", f'{{"slug": "p", "status": "{status}", "plan_path": ".TODO/p.md"}}')
        engine = str(REPO / "frontier-architect" / "scripts" / "plan_engine.py")
        return subprocess.run([sys.executable, engine, "plan-doctor", "--root", str(self.root), "--check", "ledger"],
                              capture_output=True, check=False).returncode

    @unittest.skipUnless((REPO / "frontier-architect").is_dir(), "plan engine not shipped with this copy")
    def test_contradicting_header_passes_and_ledger_contradictions_fail(self) -> None:
        head = "# P\n**Status:** COMPLETED\n\n## Milestone 1: X\n"
        self.assertEqual(self._check(head + "- [ ] t\n", "in_progress"), 0)
        self.assertEqual(self._check(head + "- [ ] t\n", "completed"), 1)
        self.assertEqual(self._check(head + "- [x] t\n", "in_progress"), 1)

    def test_is_part_of_the_checks_tier(self) -> None:
        write(self.root, "frontier-architect/scripts/plan_engine.py", "")
        (self.root / ".frontier" / "plans").mkdir(parents=True)
        with mock.patch.object(tiers, "build_ci_steps", return_value=[]):
            checks, suites = tiers.build_fast_plan(self.root, "py", {}, parse("--checks"))
        self.assertIn("plan-doctor", [c[2] for c in checks if len(c) > 2])
        self.assertEqual(suites, [])


@needs_git
class TestLineEndingStep(RepoCase):
    """The working copy is compared with `.gitattributes`: git normalizes CRLF on add, so no diff ever shows it."""

    SCRIPT = REPO / "system-diagnostics" / "scripts" / "line_endings.py"

    def setUp(self) -> None:
        super().setUp()
        write(self.root, ".gitattributes", "* text=auto eol=lf\n*.cmd text eol=crlf\n*.png binary\n")
        for name in ("a.py", "b.py", "ok.py", "run.cmd", "p.png"):
            write(self.root, name, "x\ny\n")
        commit(self.root)

    def _check(self) -> tuple[int, str]:
        res = subprocess.run([sys.executable, str(self.SCRIPT), "--root", str(self.root)], capture_output=True, text=True, check=False)
        return res.returncode, res.stdout

    def test_flags_crlf_and_mixed_only_where_lf_is_asked_for(self) -> None:
        for name in ("run.cmd", "p.png", "untracked.py"):
            (self.root / name).write_bytes(b"x\r\ny\r\n")
        self.assertEqual(self._check()[0], 0)
        (self.root / "a.py").write_bytes(b"x\r\ny\r\n")  # same content for git: only the endings changed
        (self.root / "b.py").write_bytes(b"x\r\nz\n")
        code, out = self._check()
        self.assertEqual(code, 1)
        self.assertIn("a.py: crlf", out)
        self.assertIn("b.py: mixed", out)
        for name in ("ok.py", "run.cmd", "p.png", "untracked.py"):
            self.assertNotIn(name, out)

    def test_deleted_file_passes_and_a_non_repo_is_an_error(self) -> None:
        (self.root / "a.py").unlink()
        self.assertEqual(self._check()[0], 0)
        with tempfile.TemporaryDirectory() as other:
            res = subprocess.run([sys.executable, str(self.SCRIPT), "--root", other], capture_output=True, check=False)
        self.assertEqual(res.returncode, 2)

    def test_is_part_of_the_checks_tier_where_the_script_ships(self) -> None:
        self.assertEqual(tiers.line_ending_step(self.root, "py"), [])
        write(self.root, "system-diagnostics/scripts/line_endings.py", "")
        with mock.patch.object(tiers, "build_ci_steps", return_value=[]):
            checks, _ = tiers.build_fast_plan(self.root, "py", {}, parse("--checks"))
        self.assertIn(["py", "system-diagnostics/scripts/line_endings.py", "--root", "."], checks)


@unittest.skipUnless(WORKFLOW.is_file(), "workflow not shipped with this copy")
class TestWorkflowParity(unittest.TestCase):
    def setUp(self) -> None:
        outside_regress_audit(self)

    def _plan(self, *argv: str) -> tuple[list[list[str]], list[list[str]]]:
        # GitHub's unit-test job is a shallow clone with no main branch: fix the base so only the plan is tested.
        with mock.patch.object(tiers.regress_refs, "resolve_refs", return_value={}):
            return tiers.build_fast_plan(REPO, "python", {}, parse(*argv))

    def test_local_ci_runs_everything_the_workflow_runs(self) -> None:
        runs = workflow_runs(WORKFLOW.read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(runs), 5)
        self.assertEqual(missing_locally(runs, *self._plan("--fast")), [])

    @unittest.skipUnless((REPO / "AGENTS.md").is_file(), "AGENTS.md not shipped with this copy")
    def test_regress_audit_takes_the_full_run_as_this_repos_tests(self) -> None:
        command = regress_profile.discover_test_command(REPO)["command"]
        self.assertIn("--fast", command)  # `--checks` runs no tests, so it would always look like a pass

    def test_a_new_workflow_check_is_reported(self) -> None:
        text = "      - name: New\n        run: python tools/new_check.py --strict\n      - run: |\n          python other.py\n"
        self.assertEqual(len(missing_locally(workflow_runs(text), *self._plan("--fast"))), 2)

    def test_dropping_the_regress_step_would_be_reported(self) -> None:
        checks, suites = self._plan("--fast")
        runs = workflow_runs(WORKFLOW.read_text(encoding="utf-8"))
        missing = missing_locally(runs, [c for c in checks if "regress-audit" not in c], suites)
        self.assertEqual(len(missing), 1)

    def test_checks_tier_has_the_same_checks_and_no_suites(self) -> None:
        fast, quick = self._plan("--fast"), self._plan("--checks")
        self.assertEqual((quick[0], quick[1]), (fast[0], []))
        self.assertTrue(fast[1])

    def test_pull_requests_run_for_every_base_branch(self) -> None:
        text = WORKFLOW.read_text(encoding="utf-8")
        block = re.search(r"^  pull_request:.*\n((?:    .*\n)*)", text, re.M)
        self.assertIsNotNone(block)
        self.assertNotIn("branches", block.group(1))


if __name__ == "__main__":
    unittest.main()
