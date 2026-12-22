#!/usr/bin/env python3
"""Worktree lifecycle, pipe-free test runs and delta classification (``regress_worktree``)."""

import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from _regress_fixtures import RepoCase, commit, git, needs_git, write
import regress_audit
import regress_worktree as wt

PASS_TEST = "import unittest\nclass T(unittest.TestCase):\n    def test_a(self): self.assertTrue(True)\n"


@needs_git
class TestWorktree(RepoCase):
    def test_worktree_removed_after_use_and_on_exception(self) -> None:
        write(self.root, "a.txt", "1")
        sha = commit(self.root)
        scratch = self.root / ".frontier" / "scratch"
        scratch.mkdir(parents=True)
        with wt.worktree(self.root, sha, scratch, "base") as tree:
            self.assertTrue((tree / "a.txt").is_file())
        self.assertFalse((scratch / "base").exists())
        with self.assertRaises(ValueError):
            with wt.worktree(self.root, sha, scratch, "head"):
                raise ValueError("boom")
        self.assertFalse((scratch / "head").exists())
        self.assertNotIn("head", git(self.root, "worktree", "list"))

    def test_dirty_tree_is_reported_not_stashed(self) -> None:
        write(self.root, "a.txt", "1")
        commit(self.root)
        write(self.root, "a.txt", "dirty")
        self.assertTrue(wt.is_dirty(self.root))
        self.assertEqual((self.root / "a.txt").read_text(), "dirty")

    def test_collect_tests_detects_added_and_removed(self) -> None:
        write(self.root, "tests/test_x.py", PASS_TEST)
        found = wt.collect_tests(self.root)
        self.assertEqual(found, {"tests/test_x.py::test_a"})

    def test_run_writes_log_and_parses_counts(self) -> None:
        write(self.root, "test_x.py", PASS_TEST)
        out = wt.run_tests(self.root, [sys.executable, "-m", "unittest", "-v"], self.root / "t.log", 60)
        self.assertEqual((out["status"], out["counts"]["passed"]), ("pass", 1))
        self.assertTrue(Path(out["log"]).is_file())

    def test_failing_run_names_its_tests_and_a_passing_one_names_none(self) -> None:
        write(self.root, "test_x.py", PASS_TEST + "    def test_b(self): self.fail('no')\n    def test_c(self): raise ValueError\n")
        out = wt.run_tests(self.root, [sys.executable, "-m", "unittest"], self.root / "t.log", 60)
        self.assertEqual(out["failed_tests"], ["test_x.T.test_b", "test_x.T.test_c"])
        write(self.root, "test_x.py", PASS_TEST + "# passes again\n")
        self.assertEqual(wt.run_tests(self.root, [sys.executable, "-m", "unittest"], self.root / "t.log", 60)["failed_tests"], [])

    def test_run_does_not_use_pipes(self) -> None:
        write(self.root, "a.txt", "1")
        with mock.patch.object(wt.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as run:
            wt.run_tests(self.root, ["true"], self.root / "t.log", 5)
        kwargs = run.call_args.kwargs
        self.assertNotEqual(kwargs.get("stdout"), subprocess.PIPE)
        self.assertEqual(kwargs.get("stderr"), subprocess.STDOUT)

    def test_timeout_and_missing_command(self) -> None:
        with mock.patch.object(wt.subprocess, "run", side_effect=subprocess.TimeoutExpired("x", 1)):
            self.assertEqual(wt.run_tests(self.root, ["x"], self.root / "t.log", 1)["status"], "timeout")
        self.assertEqual(wt.run_tests(self.root, ["definitely-not-a-cmd-xyz"], self.root / "u.log", 5)["status"], "fail")
        self.assertEqual(wt.run_tests(self.root, None, self.root / "v.log", 5)["status"], "UNVERIFIED")


class TestDelta(unittest.TestCase):
    def run_of(self, status: str, skipped: int = 0) -> dict:
        return {"status": status, "counts": {"skipped": skipped}}

    def test_classes(self) -> None:
        cases = [("pass", "fail", "new failure"), ("fail", "pass", "fixed"), ("fail", "fail", "still failing"), ("pass", "pass", "unchanged")]
        for b, h, want in cases:
            self.assertEqual(wt.classify_delta(self.run_of(b), self.run_of(h)), want)
        self.assertEqual(wt.classify_delta(self.run_of("UNVERIFIED"), self.run_of("pass")), "unverified")

    def test_removed_tests_and_more_skips_flag_weakened(self) -> None:
        d = wt.compute_delta({"a::t1", "a::t2"}, {"a::t1", "a::t3"}, self.run_of("pass"), self.run_of("pass"))
        self.assertEqual((d["tests_removed"], d["tests_added"], d["weakened"]), (["a::t2"], ["a::t3"], True))
        d = wt.compute_delta({"a::t1"}, {"a::t1"}, self.run_of("pass", 0), self.run_of("pass", 2))
        self.assertTrue(d["weakened"] and d["more_skips"])
        d = wt.compute_delta({"a::t1"}, {"a::t1", "a::t2"}, self.run_of("pass"), self.run_of("pass"))
        self.assertFalse(d["weakened"])

    def test_parse_counts_unittest_and_pytest(self) -> None:
        ut = "Ran 5 tests in 0.1s\n\nFAILED (failures=1, errors=1, skipped=1)\n"
        self.assertEqual(wt.parse_counts(ut), {"passed": 2, "failed": 2, "skipped": 1})
        self.assertEqual(wt.parse_counts("== 3 passed, 1 failed, 2 skipped in 0.2s =="), {"passed": 3, "failed": 1, "skipped": 2})

    def test_parse_counts_sums_multi_suite_unittest_logs(self) -> None:
        multi = (
            "Ran 10 tests in 0.2s\n\nOK (skipped=1)\n"
            "Ran 25 tests in 0.4s\n\nFAILED (failures=2)\n"
            "Ran 5 tests in 0.1s\n\nOK\n"
        )
        self.assertEqual(wt.parse_counts(multi), {"passed": 37, "failed": 2, "skipped": 1})

    def test_failed_names_in_older_unittest_and_pytest_output(self) -> None:
        old = "=" * 70 + "\nFAIL: test_a (test_x.T)\n" + "-" * 70 + "\n"
        self.assertEqual(wt.failed_tests(old), ["test_x.T.test_a"])
        self.assertEqual(wt.failed_tests("FAILED tests/test_x.py::T::test_a - assert 1\n1 failed in 0.1s\n"), ["tests/test_x.py::T::test_a"])
        self.assertEqual(wt.failed_tests("ERROR: could not connect\nOK\n"), [])

    def test_finding_names_new_failures_and_keeps_its_id(self) -> None:
        def found(names: list[str]) -> dict:
            result = {"delta": "new failure", "weakened": False, "base": {}, "head": {"failed_tests": names}}
            return regress_audit._test_findings(result, "abc")[0]
        few, many = found(["m.T.a"]), found([f"m.T.t{i}" for i in range(7)])
        self.assertTrue(few["detail"].endswith("fail at head: m.T.a"))
        self.assertTrue(many["detail"].endswith("m.T.t4 and 2 more"))
        self.assertEqual({few["id"], many["id"], found([])["id"]}, {"RA-NEW-FAILURE-d58643"})

    def test_relocated_tests_do_not_flag_weakened(self) -> None:
        d = wt.compute_delta({"a.py::t1", "a.py::t2"}, {"a.py::t1", "b.py::t2"}, self.run_of("pass"), self.run_of("pass"))
        self.assertFalse(d["weakened"])
        self.assertEqual(d["tests_removed"], [])
        self.assertEqual(d["tests_added"], [])
        self.assertEqual(d["tests_relocated"], ["a.py::t2 -> b.py::t2"])
        # 2 removed with same name, only 1 added -> 1 relocated, 1 truly removed -> weakened
        d2 = wt.compute_delta({"a.py::t1", "c.py::t1"}, {"b.py::t1"}, self.run_of("pass"), self.run_of("pass"))
        self.assertTrue(d2["weakened"])
        self.assertEqual(d2["tests_removed"], ["c.py::t1"])
        self.assertEqual(d2["tests_relocated"], ["a.py::t1 -> b.py::t1"])

    def test_renamed_prefix_related_test_is_relocated_not_removed(self) -> None:
        old = "a.py::test_advance_warns_on_unresolved_observations_in_milestone_and_plan"
        new = "b.py::test_advance_warns_on_unresolved_observations_in_milestone"
        d = wt.compute_delta({old}, {new}, self.run_of("pass"), self.run_of("pass"))
        self.assertFalse(d["weakened"])
        self.assertEqual(d["tests_relocated"], [f"{old} -> {new}"])
        # short/unrelated names must not be fuzzy-matched
        d2 = wt.compute_delta({"a.py::test_a"}, {"b.py::test_ab"}, self.run_of("pass"), self.run_of("pass"))
        self.assertTrue(d2["weakened"])


    def test_same_file_shared_stem_rename_is_relocated(self) -> None:
        old = "a.py::test_observation_hud_captures_tier3"
        new = "a.py::test_observation_hud_captures_placeholder"
        d = wt.compute_delta({old}, {new}, self.run_of("pass"), self.run_of("pass"))
        self.assertFalse(d["weakened"])
        self.assertEqual(d["tests_relocated"], [f"{old} -> {new}"])
        # cross-file shared stem is not treated as a rename
        d2 = wt.compute_delta({old}, {"b.py::test_observation_hud_captures_placeholder"}, self.run_of("pass"), self.run_of("pass"))
        self.assertTrue(d2["weakened"])

    def test_new_skipunless_tests_do_not_flag_more_skips(self) -> None:
        base_run = {"status": "pass", "counts": {"passed": 10, "skipped": 1, "failed": 0}}
        head_run = {"status": "pass", "counts": {"passed": 10, "skipped": 3, "failed": 0}}
        d = wt.compute_delta({"a::t1"}, {"a::t1", "a::t_win", "a::t_linux"}, base_run, head_run)
        self.assertFalse(d["more_skips"])
        self.assertFalse(d["weakened"])
        # existing test flipped from pass to skip still weakens
        flipped = {"status": "pass", "counts": {"passed": 9, "skipped": 2, "failed": 0}}
        d2 = wt.compute_delta({"a::t1"}, {"a::t1"}, base_run, flipped)
        self.assertTrue(d2["more_skips"] and d2["weakened"])


if __name__ == "__main__":
    unittest.main()
