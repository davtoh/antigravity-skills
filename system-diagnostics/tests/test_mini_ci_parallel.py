#!/usr/bin/env python3
"""Parallel test parts: one total, flaky files named, real failures still fail, Chrome files capped."""

from __future__ import annotations

import io
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from _regress_fixtures import RepoCase, commit, needs_git, write
import mini_ci
import mini_ci_checks
import mini_ci_parallel as par
import mini_ci_times as times
from test_mini_ci_checks import parse

PASS = "import unittest\nclass T(unittest.TestCase):\n    def test_a(self): pass\n    @unittest.skip('x')\n    def test_b(self): pass\n"
FAIL = "import unittest\nclass T(unittest.TestCase):\n    def test_a(self): self.fail('really broken')\n    def test_b(self): pass\n"
# Fails on its first run and passes on every later one.
FLAKY = """import pathlib, unittest
class T(unittest.TestCase):
    def test_a(self):
        mark = pathlib.Path(__file__).with_name('ran')
        first = not mark.exists()
        mark.touch()
        self.assertFalse(first)
"""


def step(folder: str) -> list[str]:
    return [sys.executable, "-m", "unittest", "discover", "-s", folder, "-p", "test_*.py"]


class PartsCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def run_suites(self, files: dict[str, str], jobs: int = 2, retry: bool = True) -> tuple[int, str]:
        for rel, text in files.items():
            write(self.root, rel, text)
        folders = sorted({Path(rel).parent.as_posix() for rel in files})
        out = io.StringIO()
        with redirect_stdout(out):
            code = mini_ci_checks.run_steps([], [step(f) for f in folders], self.root, None, False, jobs, retry)
        return code, out.getvalue()

    def kept_logs(self) -> list[str]:
        return sorted(p.name for p in (self.root / par.LOG_DIR).rglob("*.log"))


class TestRunParts(PartsCase):
    def test_suites_share_one_total_and_leave_no_logs(self) -> None:
        code, out = self.run_suites({"a/tests/test_x.py": PASS, "b/tests/test_x.py": PASS, "b/tests/test_empty.py": ""})
        self.assertEqual(code, 0, out)
        self.assertEqual(out.count("TOTAL"), 1)
        self.assertIn("TOTAL: 2 passed, 0 failed, 2 skipped, 0 flaky files, 3 files", out)
        self.assertEqual(self.kept_logs(), [])

    def test_flaky_file_is_named_and_its_first_log_kept(self) -> None:
        code, out = self.run_suites({"a/tests/test_flaky.py": FLAKY, "a/tests/test_ok.py": PASS})
        self.assertEqual(code, 0, out)
        self.assertIn("FLAKY a/tests/test_flaky.py", out)
        self.assertIn("2 passed, 0 failed, 1 skipped, 1 flaky files", out)
        self.assertEqual(self.kept_logs(), ["a__tests__test_flaky.py.log"])

    def test_without_retry_a_flaky_file_fails_the_run(self) -> None:
        code, out = self.run_suites({"a/tests/test_flaky.py": FLAKY}, retry=False)
        self.assertEqual(code, 1)
        self.assertNotIn("FLAKY", out)

    def test_real_failure_fails_and_every_other_file_still_runs(self) -> None:
        code, out = self.run_suites({"a/tests/test_bad.py": FAIL, "b/tests/test_ok.py": PASS})
        self.assertEqual(code, 1)
        self.assertIn("FAILED a/tests/test_bad.py", out)
        self.assertIn("really broken", out)
        self.assertIn("2 passed, 1 failed", out)
        self.assertEqual(self.kept_logs(), ["a__tests__test_bad.py.log", "a__tests__test_bad.py.retry.log"])

    def test_file_that_crashes_before_its_summary_is_a_failure(self) -> None:
        code, out = self.run_suites({"a/tests/test_crash.py": "import os\nos._exit(9)\n"})
        self.assertEqual(code, 1)
        self.assertIn("0 passed, 1 failed", out)


class TestPlanning(PartsCase):
    def test_nested_tests_and_other_runners_are_not_split(self) -> None:
        write(self.root, "a/tests/test_x.py", PASS)
        write(self.root, "a/tests/sub/test_y.py", PASS)
        suites = [step("a/tests"), ["npm", "test"], [sys.executable, "-m", "pytest"]]
        self.assertEqual(par.split_suites(suites, self.root), ([], suites))

    def test_chrome_is_found_through_imported_fixtures(self) -> None:
        for name, text in {"_page": "from cdp_chrome import find_chrome_executable\n", "_mid": "import _page\n",
                           "test_ui": "from _mid import x\n", "test_plain": "import json\n"}.items():
            write(self.root, f"a/tests/{name}.py", text)
        self.assertEqual(par.chrome_files(self.root / "a/tests"), {"_page.py", "_mid.py", "test_ui.py"})

    def test_queue_caps_chrome_parts_and_fills_the_rest(self) -> None:
        parts = [par.Part(f"c{i}", (), True) for i in range(6)] + [par.Part("plain", ())]
        queue = par._Queue(parts)
        taken = [queue.take() for _ in range(6)]
        self.assertEqual([p.name if p else None for p in taken], ["c0", "c1", "c2", "c3", "plain", None])
        queue.done(taken[0])
        self.assertEqual(queue.take().name, "c4")

    def test_slowest_files_of_the_last_run_start_first(self) -> None:
        parts = [par.Part("quick", (), size=9), par.Part("chrome", (), True), par.Part("slow", ()), par.Part("new", ())]
        queue = par._Queue(parts, {"quick": 0.1, "chrome": 5.0, "slow": 40.0})
        self.assertEqual([queue.take().name for _ in parts], ["new", "slow", "chrome", "quick"])

    def test_times_are_kept_per_file_and_a_damaged_record_is_ignored(self) -> None:
        write(self.root, times.TIMES.as_posix(), '{"a/tests/test_gone.py": 9, "a/tests/test_bad.py": 7}')
        self.run_suites({"a/tests/test_ok.py": PASS, "a/tests/test_bad.py": FAIL})
        kept = times.load(self.root)
        self.assertEqual(sorted(kept), ["a/tests/test_bad.py", "a/tests/test_ok.py"])
        self.assertEqual(kept["a/tests/test_bad.py"], 7, "a failed run says nothing about the usual time")
        for text in ("{", "[]", '{"a": "x"}'):
            write(self.root, times.TIMES.as_posix(), text)
            self.assertEqual(times.load(self.root), {}, text)

    def test_time_line_warns_only_over_the_target(self) -> None:
        self.assertNotIn("WARNING", times.summary("fast", 119))
        self.assertIn("WARNING: over the target of 120 s", times.summary("fast", 121))
        self.assertIn("WARNING: over the target of 10 s", times.summary("checks", 11))

    def test_script_runs_every_suite_with_all(self) -> None:
        for rel, text in {"a/tests/test_x.py": PASS, "b/tests/test_y.py": FAIL, "c-workspace/tests/test_z.py": FAIL}.items():
            write(self.root, rel, text)
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(par.main(["--root", str(self.root), "--all"]), 1)
        self.assertIn("2 passed, 1 failed, 1 skipped, 0 flaky files, 2 files", out.getvalue())

    def test_script_with_nothing_to_run_is_an_error(self) -> None:
        with redirect_stderr(io.StringIO()):
            self.assertEqual(par.main(["--root", str(self.root), "--all"]), 2)
            for argv in ([], ["--all", "a/tests/test_x.py"]):
                with self.assertRaises(SystemExit):
                    par.main(["--root", str(self.root), *argv])

    def test_jobs_never_pass_half_the_cores(self) -> None:
        for cores, jobs in ((1, 1), (10, 5), (None, 1)):
            with mock.patch.object(par.os, "cpu_count", return_value=cores):
                self.assertEqual(par.default_jobs(), jobs)

    def test_other_repos_and_targeted_runs_stay_serial(self) -> None:
        self.assertEqual(mini_ci.resolve_jobs(self.root, parse()), 1)
        self.assertEqual(mini_ci.resolve_jobs(self.root, parse("--jobs", "3")), 3)
        for skill in ("a", "b"):
            write(self.root, f"{skill}/tests/test_x.py", PASS)
        self.assertEqual(mini_ci.resolve_jobs(self.root, parse()), par.default_jobs())
        self.assertEqual(mini_ci.resolve_jobs(self.root, parse("--tests", "a/tests")), 1)

    def test_script_names_a_missing_file(self) -> None:
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(par.main(["--root", str(self.root), "a/tests/test_gone.py"]), 2)
        self.assertIn("test_gone.py", err.getvalue())


@needs_git
class TestContractStep(RepoCase):
    def setUp(self) -> None:
        super().setUp()
        for rel in (mini_ci_checks._PARALLEL, "a/tests/test_skill_evals.py", "a/tests/test_token_baseline.py",
                    "a/tests/test_mini_ci_checks.py", "a/tests/test_other.py", "a/SKILL.md"):
            write(self.root, rel, "")
        commit(self.root)

    def files(self) -> list[str]:
        steps = mini_ci_checks.contract_step(self.root, "py")
        return steps[0][4:] if steps else []

    def test_only_the_tests_of_changed_docs_run(self) -> None:
        write(self.root, "a/scripts/x.py", "1\n")
        self.assertEqual(self.files(), [])
        write(self.root, "a/references/new.md", "text\n")
        self.assertEqual(self.files(), ["a/tests/test_skill_evals.py", "a/tests/test_token_baseline.py"])

    def test_a_changed_workflow_runs_the_parity_test(self) -> None:
        write(self.root, ".github/workflows/ci.yml", "on: push\n")
        self.assertEqual(self.files(), ["a/tests/test_mini_ci_checks.py"])

    def test_a_committed_skill_change_still_counts(self) -> None:
        import regress_refs
        base = regress_refs.rev_parse(self.root, "HEAD")
        write(self.root, "a/SKILL.md", "more\n")
        commit(self.root)
        with mock.patch.object(regress_refs, "resolve_refs", return_value={"base_sha": base}):
            self.assertIn("a/tests/test_skill_evals.py", self.files())


if __name__ == "__main__":
    unittest.main()
