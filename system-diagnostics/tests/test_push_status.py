#!/usr/bin/env python3
"""``push_status`` with real git and a fake ``gh``: these tests never use the network."""

import contextlib
import io
import json
import subprocess
import unittest
from unittest import mock

from _regress_fixtures import RepoCase, commit, git, needs_git, write
import push_status as ps

REAL_RUN = subprocess.run


def run_of(sha: str, conclusion: str = "success", at: str = "2026-01-01", status: str = "completed") -> dict:
    return {"headSha": sha, "status": status, "conclusion": conclusion, "createdAt": at, "url": f"https://ci/{at}"}


class _PushStatusBase(RepoCase):
    def setUp(self) -> None:
        super().setUp()
        self.calls: list[list[str]] = []
        write(self.root, ".github/workflows/ci.yml", "on: push\n")
        commit(self.root, "base")
        git(self.root, "checkout", "-q", "-b", "feat")

    def status(self, runs: object = None, code: int = 0, stderr: str = "", error: Exception | None = None,
               others: list[dict] | None = None) -> dict | None:
        """``runs`` answers the query for this branch, ``others`` the one for every branch."""
        def fake(cmd: list[str], **kw: object) -> subprocess.CompletedProcess:
            self.calls.append(cmd)
            if cmd[0] != "gh":
                return REAL_RUN(cmd, **kw)
            if error:
                raise error
            answer = runs if "--branch" in cmd else (others or [])
            return subprocess.CompletedProcess(cmd, code, answer if isinstance(answer, str) else json.dumps(answer), stderr)
        with mock.patch.object(subprocess, "run", side_effect=fake):
            return ps.push_status(self.root)

    def commits(self, n: int, name: str = "f") -> str:
        for i in range(n):
            write(self.root, f"{name}{i}.txt", name)
            commit(self.root, f"{name} {i}")
        return git(self.root, "rev-parse", "HEAD")


@needs_git
class TestPushStatus(_PushStatusBase):
    def test_counts_commits_since_the_checked_one_and_suggests_at_five(self) -> None:
        sha = self.commits(1)
        self.commits(4, "a")
        text = "\n".join(ps.render(self.status([run_of(sha)])))
        self.assertIn("4 commit(s) not checked; last result passed", text)
        self.assertNotIn("consider a push", text)
        self.commits(1, "b")
        text = "\n".join(ps.render(self.status([run_of(sha)])))
        self.assertIn("5 commit(s) not checked", text)
        self.assertIn("consider a push", text)

    def test_one_failed_run_makes_the_commit_failed(self) -> None:
        sha = self.commits(1)
        res = self.status([run_of(sha, "success", "2026-01-02"), run_of(sha, "failure", "2026-01-01")])
        self.assertEqual((res["last_result"], res["unchecked"], res["url"]), ("FAILED", 0, "https://ci/2026-01-01"))

    def test_a_failed_last_run_is_a_warning_that_names_the_run(self) -> None:
        sha = self.commits(1)
        red = {**run_of(sha, "failure"), "workflowName": "Skills CI", "databaseId": 4242}
        text = "\n".join(ps.render(self.status([red])))
        self.assertIn("WARNING: the last GitHub run 4242 (Skills CI) on feat FAILED: https://ci/2026-01-01", text)
        self.assertIn("gh run view 4242 --log-failed", text)
        self.assertIn(["gh", "run", "list", "--branch", "feat"], [c[:5] for c in self.calls])

    def test_a_green_last_run_or_no_gh_gives_no_warning(self) -> None:
        sha = self.commits(1)
        self.assertNotIn("WARNING", "\n".join(ps.render(self.status([run_of(sha)]))))
        for kw in ({"error": FileNotFoundError("gh")}, {"code": 1, "stderr": "error connecting to api.github.com"}):
            self.assertNotIn("WARNING", "\n".join(ps.render(self.status(**kw))))

    def test_cancelled_and_running_runs_do_not_count_as_checked(self) -> None:
        old = self.commits(1)
        new = self.commits(1, "a")
        res = self.status([run_of(new, "", "2026-01-03", "in_progress"), run_of(new, "cancelled", "2026-01-02"), run_of(old)])
        self.assertEqual((res["last_sha"], res["unchecked"], res["running"]), (old, 1, True))

    def test_no_run_yet_counts_from_main(self) -> None:
        self.commits(2)
        res = self.status([])
        self.assertEqual((res["unchecked"], res["last_result"]), (2, "none"))
        self.assertIn("no finished run", ps.render(res)[0])
        self.assertIn("counted from main", "\n".join(ps.render(res)))


@needs_git
class TestNewBranchOnCheckedCommits(_PushStatusBase):
    """A branch without a finished run of its own uses the newest one of the commits it is built on."""

    def test_the_run_of_an_earlier_branch_is_used(self) -> None:
        self.commits(3)
        checked = git(self.root, "rev-parse", "HEAD")
        git(self.root, "checkout", "-q", "-b", "next")
        self.commits(1, "n")
        res = self.status([], others=[{**run_of(checked), "headBranch": "feat"}])
        self.assertEqual((res["unchecked"], res["last_sha"], res["last_result"]), (1, checked, "passed"))
        self.assertIn("no finished run of its own", "\n".join(ps.render(res)))
        self.assertIn("feat", res["note"])

    def test_a_red_run_below_this_branch_warns_with_the_branch_it_ran_on(self) -> None:
        checked = self.commits(1)
        git(self.root, "checkout", "-q", "-b", "next")
        red = {**run_of(checked, "failure"), "headBranch": "feat", "databaseId": 77}
        self.assertIn("run 77 on feat FAILED", "\n".join(ps.render(self.status([], others=[red]))))

    def test_runs_of_unrelated_or_unknown_commits_are_ignored(self) -> None:
        checked = self.commits(1)
        git(self.root, "checkout", "-q", "-b", "side")
        side = self.commits(1, "s")
        git(self.root, "checkout", "-q", "feat")
        self.commits(1, "a")
        others = [run_of(side, "failure", "2026-01-04"), run_of("0" * 39 + "1", "failure", "2026-01-03"), run_of(checked)]
        res = self.status([], others=others)
        self.assertEqual((res["last_sha"], res["last_result"], res["unchecked"]), (checked, "passed", 1))

    def test_a_finished_run_of_this_branch_needs_no_second_query(self) -> None:
        sha = self.commits(1)
        self.status([run_of(sha)])
        self.assertEqual(len([c for c in self.calls if c[0] == "gh"]), 1)


@needs_git
class TestRedOnly(_PushStatusBase):
    """What ``plan_engine next`` prints: the red run and nothing else."""

    def test_only_a_failed_run_is_printed(self) -> None:
        sha = self.commits(6)
        red = ps.render_red(self.status([{**run_of(sha, "failure"), "databaseId": 5}]))
        self.assertEqual(len(red), 1)
        self.assertIn("run 5 on feat FAILED", red[0])
        self.assertEqual(ps.render_red(self.status([run_of(sha)])), [])

    def test_no_gh_no_network_and_no_workflows_are_quiet(self) -> None:
        for kw in ({"error": FileNotFoundError("gh")}, {"error": subprocess.TimeoutExpired("gh", 3)}, {"code": 1, "stderr": "offline"}):
            self.assertEqual(ps.render_red(self.status(**kw)), [])
        self.assertEqual(ps.render_red(None), [])


@needs_git
class TestExplainedRun(_PushStatusBase):
    """A failed run whose cause a later commit fixes: recorded once, never shown as passed."""

    def setUp(self) -> None:
        super().setUp()
        self.red_sha = self.commits(1)
        self.fix = self.commits(1, "fix")
        self.red = {**run_of(self.red_sha, "failure"), "databaseId": 42}

    def explain(self, run_id: str, rev: str) -> int:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return ps.main(["--root", str(self.root), "--explain", run_id, "--commit", rev])

    def red_line(self, *runs: dict) -> str:
        lines = ps.render_red(self.status(list(runs)))
        self.assertEqual(len(lines), 1)
        return lines[0]

    def test_a_recorded_run_is_one_line_and_still_failed(self) -> None:
        self.assertIn("--explain 42 --commit", self.red_line(self.red))
        self.assertEqual(self.explain("42", "HEAD"), 0)
        line = self.red_line(self.red)
        for part in ("run 42", "FAILED", self.fix[:10], "not confirmed until pushed", "1 commit(s)"):
            self.assertIn(part, line)
        self.assertNotIn("WARNING", line)
        res = self.status([self.red]) or {}
        self.assertEqual((res["last_result"], res["unchecked"]), ("FAILED", 1))
        self.assertIn("last result FAILED", ps.render(res)[0])

    def test_a_newer_failed_run_warns_again(self) -> None:
        self.explain("42", "HEAD")
        newer = {**run_of(self.fix, "failure", "2026-01-02"), "databaseId": 43}
        self.assertIn("WARNING: the last GitHub run 43", self.red_line(newer, self.red))

    def test_another_failed_run_of_the_same_commit_is_not_hidden(self) -> None:
        self.explain("42", "HEAD")
        other = {**run_of(self.red_sha, "failure", "2026-01-01"), "databaseId": 41}
        self.assertIn("WARNING: the last GitHub run 41", self.red_line(self.red, other))

    def test_a_commit_that_left_the_history_no_longer_explains(self) -> None:
        self.explain("42", "HEAD")
        git(self.root, "reset", "-q", "--hard", "HEAD~1")
        self.assertIn("WARNING", self.red_line(self.red))

    def test_a_commit_the_run_already_tested_does_not_explain_it(self) -> None:
        self.explain("42", self.red_sha)
        self.assertIn("WARNING", self.red_line(self.red))

    def test_bad_input_records_nothing(self) -> None:
        git(self.root, "checkout", "-q", "-b", "side", "main")
        side = self.commits(1, "side")
        git(self.root, "checkout", "-q", "feat")
        for run_id, rev in (("42", side), ("42", "no-such-rev"), ("latest", "HEAD")):
            self.assertEqual(self.explain(run_id, rev), 2)
        self.assertFalse((self.root / ps.EXPLAINED).exists())

    def test_an_unreadable_record_is_ignored_and_can_be_replaced(self) -> None:
        for broken in ("{", "[]", '{"42": 7}'):
            write(self.root, ps.EXPLAINED.as_posix(), broken)
            self.assertIn("WARNING", self.red_line(self.red))
        self.assertEqual(self.explain("42", "HEAD"), 0)
        self.assertNotIn("WARNING", self.red_line(self.red))

    def test_without_gh_recording_works_and_nothing_is_claimed(self) -> None:
        self.assertEqual(self.explain("42", "HEAD"), 0)
        res = self.status(error=FileNotFoundError("gh")) or {}
        self.assertEqual(res["state"], "UNVERIFIED")
        self.assertEqual(ps.render_red(res), [])


@needs_git
class TestPushStatusEdges(_PushStatusBase):
    def test_after_a_rebase_only_new_content_counts(self) -> None:
        checked = self.commits(3)
        git(self.root, "checkout", "-q", "main")
        self.commits(1, "main")
        git(self.root, "checkout", "-q", "feat")
        git(self.root, "rebase", "-q", "main")
        self.commits(1, "new")
        res = self.status([run_of(checked)])
        # `main 0` reached this branch with the rebase, so it is new here too.
        self.assertEqual(res["unchecked"], 2)
        self.assertIn("rewritten", "\n".join(ps.render(res)))

    def test_checked_commit_missing_from_the_clone(self) -> None:
        self.commits(2)
        res = self.status([run_of("0" * 39 + "1")])
        self.assertEqual(res["unchecked"], 2)
        self.assertIn("not in this clone", res["note"])

    def test_gh_problems_are_unverified_with_the_reason(self) -> None:
        cases = (({"error": FileNotFoundError("gh")}, "not installed"), ({"error": subprocess.TimeoutExpired("gh", 15)}, "did not answer"),
                 ({"code": 1, "stderr": "error connecting to api.github.com\nmore"}, "error connecting"), ({"runs": "<html>"}, "unreadable"))
        for kw, reason in cases:
            with self.subTest(reason):
                line = ps.render(self.status(**kw))[0]
                self.assertIn("UNVERIFIED", line)
                self.assertIn(reason, line)

    def test_detached_head_is_unverified(self) -> None:
        git(self.root, "checkout", "-q", "--detach")
        self.assertEqual(self.status([])["state"], "UNVERIFIED")

    def test_repo_without_workflows_is_silent_and_never_calls_gh(self) -> None:
        git(self.root, "rm", "-q", ".github/workflows/ci.yml")
        self.assertEqual(ps.render(self.status([])), [])
        self.assertNotIn("gh", [c[0] for c in self.calls])

    def test_it_never_pushes(self) -> None:
        self.commits(6)
        self.status([])
        self.assertFalse([c for c in self.calls if "push" in c])


if __name__ == "__main__":
    unittest.main()
