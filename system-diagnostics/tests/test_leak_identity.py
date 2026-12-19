#!/usr/bin/env python3
"""Author and committer identities in ``leak-scan --range`` and the identity of the next commit (``--pending``, commit-hint).

The private term is a made-up word and must never appear in any output.
"""

from __future__ import annotations

import argparse
import io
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
import leak_identity
import leak_scan
from test_leak_guard_git import ENV, TERM, parse

BAD_EMAIL = f"{TERM}@example.com"


def _scan(root, *argv: str, env: dict[str, str] | None = None) -> tuple[int, str]:
    out, err = io.StringIO(), io.StringIO()
    with mock.patch.dict(os.environ, env or ENV), redirect_stdout(out), redirect_stderr(err):
        code = leak_scan.cmd_leak_scan(parse("--root", str(root), *argv))
    return code, out.getvalue() + err.getvalue()


@needs_git
class RangeIdentities(RepoCase):
    def setUp(self) -> None:
        super().setUp()
        write(self.root, "README.md", "intro\n")
        self.base = commit(self.root, "base")

    def test_author_and_committer_hits_name_the_role_not_the_value(self) -> None:
        write(self.root, "a.md", "fine\n")
        git(self.root, "add", "-A")
        with mock.patch.dict(os.environ, {"GIT_AUTHOR_EMAIL": BAD_EMAIL, "GIT_COMMITTER_NAME": f"{TERM} Smith"}):
            git(self.root, "commit", "-q", "-m", "clean message")
        sha = git(self.root, "rev-parse", "HEAD")
        code, out = _scan(self.root, "--range", f"{self.base}..HEAD")
        self.assertEqual(code, 1)
        self.assertIn(f"commit:{sha[:12]} author  rule FRONTIER_PRIVATE_TERMS#1", out)
        self.assertIn(f"commit:{sha[:12]} committer  rule FRONTIER_PRIVATE_TERMS#1", out)
        self.assertNotIn(TERM, out)
        code, out = _scan(self.root, "--range", f"{self.base}..HEAD", "--messages")
        self.assertEqual(code, 1)
        self.assertIn("author", out)

    def test_clean_identities_pass(self) -> None:
        commit(self.root, "another")
        self.assertEqual(_scan(self.root, "--range", f"{self.base}..HEAD")[0], 0)

    def test_allow_entry_covers_an_identity(self) -> None:
        write(self.root, "a.md", "fine\n")
        git(self.root, "add", "-A")
        with mock.patch.dict(os.environ, {"GIT_AUTHOR_EMAIL": BAD_EMAIL}):
            git(self.root, "commit", "-q", "-m", "m")
        env = {leak_guard.ENV_VAR: f"{TERM},!{BAD_EMAIL}"}
        self.assertEqual(_scan(self.root, "--range", f"{self.base}..HEAD", env=env)[0], 0)

    def test_scan_range_identities_guards_oserror(self) -> None:
        rules = leak_guard.load_rules(self.root, ENV)
        with mock.patch.object(leak_identity.subprocess, "run", side_effect=OSError("missing git")):
            self.assertEqual(leak_identity.scan_range_identities(self.root, f"{self.base}..HEAD", rules), [])


@needs_git
class PendingIdentity(RepoCase):
    def test_config_email_with_a_term_is_refused_with_the_fix(self) -> None:
        git(self.root, "config", "user.email", BAD_EMAIL)
        code, out = _scan(self.root, "--pending")
        self.assertEqual(code, 1)
        self.assertIn("next commit author  rule FRONTIER_PRIVATE_TERMS#1", out)
        self.assertIn("git config user.email", out)

    def test_env_identity_wins_over_config(self) -> None:
        git(self.root, "config", "user.email", BAD_EMAIL)
        with mock.patch.dict(os.environ, {"GIT_AUTHOR_EMAIL": "ok@example.com"}):
            self.assertEqual(leak_identity.pending_identity(self.root)[1], "ok@example.com")
        env = {**ENV, "GIT_AUTHOR_EMAIL": "ok@example.com"}
        with mock.patch.dict(os.environ, env):
            self.assertEqual(leak_identity.scan_pending_identity(self.root, leak_guard.load_rules(self.root, ENV)), [])

    def test_allow_entry_for_the_identity(self) -> None:
        git(self.root, "config", "user.email", BAD_EMAIL)
        env = {leak_guard.ENV_VAR: f"{TERM},!{BAD_EMAIL}"}
        self.assertEqual(_scan(self.root, "--pending", env=env)[0], 0)

    def test_committer_env_with_a_term_is_refused(self) -> None:
        with mock.patch.dict(os.environ, {**ENV, "GIT_COMMITTER_EMAIL": BAD_EMAIL}):
            code, out = _scan(self.root, "--pending", env={**ENV, "GIT_COMMITTER_EMAIL": BAD_EMAIL})
        self.assertEqual(code, 1)
        self.assertIn("next commit committer  rule FRONTIER_PRIVATE_TERMS#1", out)
        self.assertIn("git config user.email", out)
        self.assertNotIn(TERM, out)

    def test_commit_hint_refuses_before_the_commit(self) -> None:
        git(self.root, "config", "user.email", BAD_EMAIL)
        write(self.root, "page.md", "fine\n")
        ns = argparse.Namespace(root=str(self.root), plan=None, title="add page", verify="x", json=False, no_regress=True)
        out = io.StringIO()
        with mock.patch.dict(os.environ, ENV), redirect_stdout(out), redirect_stderr(io.StringIO()), \
                mock.patch.object(commit_hint, "push_status", return_value={}), mock.patch.object(commit_hint, "render", return_value=[]):
            code = commit_hint.cmd_commit_hint(ns)
        self.assertEqual(code, 3)
        self.assertIn("REFUSED", out.getvalue())
        self.assertIn("git config user.email", out.getvalue())
        self.assertNotIn("git commit", out.getvalue())
        self.assertNotIn(TERM, out.getvalue())
