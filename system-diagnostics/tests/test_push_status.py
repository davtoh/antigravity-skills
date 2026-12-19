#!/usr/bin/env python3
"""``push_status`` with real git and a fake ``gh``: these tests never use the network."""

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

    def status(self, runs: object = None, code: int = 0, stderr: str = "", error: Exception | None = None) -> dict | None:
        def fake(cmd: list[str], **kw: object) -> subprocess.CompletedProcess:
            self.calls.append(cmd)
            if cmd[0] != "gh":
                return REAL_RUN(cmd, **kw)
            if error:
                raise error
            return subprocess.CompletedProcess(cmd, code, runs if isinstance(runs, str) else json.dumps(runs), stderr)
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
