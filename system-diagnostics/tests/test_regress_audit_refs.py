#!/usr/bin/env python3
"""Ref resolution matrix row for ``regress_refs``."""

import unittest
from unittest import mock

from _regress_fixtures import RepoCase, commit, git, needs_git, write
import regress_refs as rr


@needs_git
class TestRefs(RepoCase):
    def _two_commits(self) -> tuple[str, str]:
        write(self.root, "a.txt", "1")
        first = commit(self.root)
        git(self.root, "checkout", "-q", "-b", "feat")
        write(self.root, "a.txt", "2")
        return first, commit(self.root)

    def test_defaults_to_merge_base_with_main(self) -> None:
        first, second = self._two_commits()
        res = rr.resolve_refs(self.root)
        self.assertEqual((res["base_sha"], res["head_sha"], res["head_name"]), (first, second, "feat"))
        self.assertEqual(res["base_source"], "merge-base:main")

    def test_detached_head_uses_sha(self) -> None:
        _, second = self._two_commits()
        git(self.root, "checkout", "-q", "--detach")
        self.assertTrue(rr.resolve_refs(self.root)["head_name"].startswith("detached@" + second[:10]))

    def test_falls_back_to_master(self) -> None:
        write(self.root, "a.txt", "1")
        commit(self.root)
        git(self.root, "branch", "-m", "main", "master")
        git(self.root, "checkout", "-q", "-b", "feat")
        write(self.root, "a.txt", "2")
        commit(self.root)
        self.assertEqual(rr.resolve_refs(self.root)["base_source"], "merge-base:master")

    def test_no_main_or_master_is_typed_error(self) -> None:
        write(self.root, "a.txt", "1")
        commit(self.root)
        git(self.root, "branch", "-m", "main", "trunk")
        self.assertEqual(rr.resolve_refs(self.root)["error"], "no-base")

    def test_explicit_base_commit_and_bad_base(self) -> None:
        first, _ = self._two_commits()
        self.assertEqual(rr.resolve_refs(self.root, None, first)["base_sha"], first)
        self.assertEqual(rr.resolve_refs(self.root, None, "nope-ref")["error"], "bad-base")

    def test_pr_number_forms_parse(self) -> None:
        for raw in ("11", "#11", "https://github.com/o/r/pull/11"):
            self.assertEqual(rr.parse_pr_number(raw), "11")
        self.assertIsNone(rr.parse_pr_number("feature/x"))

    def test_pr_resolution_via_gh_and_failures(self) -> None:
        first, _ = self._two_commits()
        with mock.patch.object(rr, "_resolve_pr", return_value={"base_sha": first, "base_source": "pr:#11"}):
            self.assertEqual(rr.resolve_refs(self.root, None, "#11")["base_source"], "pr:#11")
        with mock.patch("regress_refs.subprocess.run", side_effect=FileNotFoundError):
            err = rr._resolve_pr(self.root, "11", first)
        self.assertEqual(err["error"], "gh-unavailable")
        self.assertIn("pass a commit instead", err["message"])
        bad = mock.Mock(returncode=1, stdout="")
        with mock.patch("regress_refs.subprocess.run", return_value=bad):
            self.assertEqual(rr._resolve_pr(self.root, "11", first)["error"], "gh-failed")

    def test_prefers_origin_main_when_local_main_is_strict_ancestor(self) -> None:
        first, second = self._two_commits()
        rr.git(self.root, "branch", "main", first)
        rr.git(self.root, "update-ref", "refs/remotes/origin/main", second)
        res = rr._default_base(self.root, second)
        self.assertEqual((res["base_sha"], res["base_source"]), (second, "merge-base:origin/main"))

    def test_not_a_repo(self) -> None:
        import tempfile
        from pathlib import Path
        plain = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(__import__("shutil").rmtree, plain, True)
        self.assertEqual(rr.resolve_refs(plain)["error"], "not-a-repo")


if __name__ == "__main__":
    unittest.main()
