#!/usr/bin/env python3
"""``commit_apply`` and ``commit-hint --commit <id>``: what is committed, the id that binds it, and every refusal."""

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

from _regress_fixtures import RepoCase, commit, git, needs_git, write  # noqa: E402
import commit_apply  # noqa: E402
import commit_hint  # noqa: E402
import leak_guard  # noqa: E402

TERM = "zorblax"
QUIET = {"FRONTIER_AGENT": "1", "CLAUDECODE": "1"}


class ApplyCase(RepoCase):
    def setUp(self) -> None:
        super().setUp()
        git(self.root, "config", "core.hooksPath", str(self.root / ".git" / "hooks"))  # no global hooks in tests
        write(self.root, "s/keep.py", "a = 1\n")
        write(self.root, "s/gone.py", "b = 1\n")
        commit(self.root, "base")

    def status(self) -> str:
        """Porcelain status without ``.frontier/``, where the shown hint is kept."""
        return "\n".join(ln for ln in git(self.root, "status", "--porcelain").splitlines() if ".frontier/" not in ln).strip()

    def hint(self, **kw: object) -> tuple[int, str]:
        ns = argparse.Namespace(**{"root": str(self.root), "plan": None, "title": "t", "verify": "v", "json": False,
                                   "no_regress": True, "for_audience": "agent", **kw})
        out = io.StringIO()
        with mock.patch.dict(os.environ, QUIET), redirect_stdout(out), redirect_stderr(io.StringIO()), \
                mock.patch.object(commit_hint, "push_status", return_value={}), mock.patch.object(commit_hint, "render", return_value=[]):
            code = commit_hint.cmd_commit_hint(ns)
        return code, out.getvalue()

    def shown_id(self) -> str:
        code, out = self.hint()
        self.assertEqual(code, 0, out)
        return out.strip().splitlines()[-1].split("--commit ")[1]


@needs_git
class ChangeSet(ApplyCase):
    def test_nothing_staged_covers_new_and_deleted_files(self) -> None:
        write(self.root, "s/new.py", "c = 1\n")
        (self.root / "s" / "gone.py").unlink()
        write(self.root, ".frontier/x.json", "{}")
        changes, staged = commit_apply.change_set(self.root)
        self.assertFalse(staged)
        self.assertEqual(sorted(p for _, p in changes), ["s/gone.py", "s/new.py"])

    def test_commit_stages_exactly_the_listed_paths_deletions_included(self) -> None:
        write(self.root, "s/new.py", "c = 1\n")
        (self.root / "s" / "gone.py").unlink()
        code, out = self.hint(commit=self.shown_id(), trailer=["Co-Authored-By: Bot <bot@example.test>"])
        self.assertEqual(code, 0, out)
        self.assertIn("[commit-hint] committed", out)
        self.assertEqual(self.status(), "")
        body = git(self.root, "log", "-1", "--format=%B")
        self.assertEqual(body, "feat(s): t\n\nVerification: v\nCo-Authored-By: Bot <bot@example.test>")
        self.assertEqual(git(self.root, "show", "--name-status", "--format=", "HEAD").split(), ["D", "s/gone.py", "A", "s/new.py"])

    def test_partly_staged_index_commits_only_the_staged_files(self) -> None:
        write(self.root, "s/keep.py", "a = 2\n")
        write(self.root, "s/other.py", "d = 1\n")
        git(self.root, "add", "s/other.py")
        changes, staged = commit_apply.change_set(self.root)
        self.assertEqual((staged, [p for _, p in changes]), (True, ["s/other.py"]))
        code, out = self.hint(commit=self.shown_id())
        self.assertEqual(code, 0, out)
        self.assertEqual(self.status(), "M s/keep.py")
        self.assertEqual(git(self.root, "show", "--name-only", "--format=", "HEAD"), "s/other.py")


@needs_git
class Refusals(ApplyCase):
    def test_stale_id_after_an_edit_refuses_with_a_fresh_hint(self) -> None:
        write(self.root, "s/keep.py", "a = 2\n")
        old = self.shown_id()
        write(self.root, "s/keep.py", "a = 3\n")
        code, out = self.hint(commit=old, title=None, verify=None)
        self.assertEqual(code, 4)
        self.assertIn(f"id {old} no longer matches", out)
        fresh = out.strip().splitlines()[-1].split("--commit ")[1]
        self.assertNotEqual(fresh, old)
        self.assertIn("fix(s): t", out)
        self.assertIn("Verification: not run", out)  # a run on the old content is not claimed for the new one
        self.assertEqual(self.status(), "M s/keep.py")
        self.assertEqual(self.hint(commit=fresh)[0], 0)

    def test_unknown_id_refuses(self) -> None:
        write(self.root, "s/keep.py", "a = 2\n")
        self.shown_id()
        self.assertEqual(self.hint(commit="000000000000")[0], 4)
        self.assertEqual(self.status(), "M s/keep.py")

    def test_placeholder_title_refuses(self) -> None:
        write(self.root, "s/keep.py", "a = 2\n")
        msg = f"fix(s): {commit_apply.TITLE_PLACEHOLDER}\n\nVerification: v"
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(commit_apply.apply(self.root, msg, ["s/keep.py"], False), 5)
        self.assertIn("placeholder", out.getvalue())
        self.assertEqual(self.status(), "M s/keep.py")

    def test_leak_only_in_a_trailer_refuses(self) -> None:
        write(self.root, "s/keep.py", "a = 2\n")
        commit_id = self.shown_id()
        with mock.patch.dict(os.environ, {leak_guard.ENV_VAR: TERM}):
            code, out = self.hint(commit=commit_id, trailer=[f"Co-Authored-By: {TERM} <x@example.test>"])
        self.assertEqual(code, 5)
        self.assertIn("leak-scan found client data", out)
        self.assertNotIn(TERM, out)
        self.assertEqual(self.status(), "M s/keep.py")

    def test_merge_in_progress_refuses(self) -> None:
        write(self.root, "s/keep.py", "a = 2\n")
        commit_id = self.shown_id()
        (self.root / ".git" / "MERGE_HEAD").write_text(git(self.root, "rev-parse", "HEAD") + "\n", encoding="utf-8")
        code, out = self.hint(commit=commit_id)
        self.assertEqual(code, 5)
        self.assertIn("a merge is in progress", out)

    def test_clean_tree_refuses(self) -> None:
        self.assertEqual(self.hint(commit="abc")[0], 1)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(commit_apply.apply(self.root, "fix(s): t", [], False), 5)

    def test_staging_identical_changes_after_hint_warns_and_commits(self) -> None:
        write(self.root, "s/new.py", "c = 1\n")
        (self.root / "s" / "gone.py").unlink()
        old = self.shown_id()
        git(self.root, "add", "-A", "--", "s/new.py", "s/gone.py")
        ns = argparse.Namespace(root=str(self.root), plan=None, title="t", verify="v", json=False,
                                no_regress=True, for_audience="agent", commit=old)
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, QUIET), redirect_stdout(out), redirect_stderr(err), \
                mock.patch.object(commit_hint, "push_status", return_value={}), mock.patch.object(commit_hint, "render", return_value=[]):
            code = commit_hint.cmd_commit_hint(ns)
        self.assertEqual(code, 0, out.getvalue())
        self.assertIn("WARNING: files were staged after hint", err.getvalue())
        self.assertIn("[commit-hint] committed", out.getvalue())
        self.assertEqual(self.status(), "")

    def test_staging_stale_content_after_hint_still_refuses(self) -> None:
        write(self.root, "s/keep.py", "a = 2\n")
        old = self.shown_id()
        write(self.root, "s/keep.py", "a = 3\n")
        git(self.root, "add", "s/keep.py")
        write(self.root, "s/keep.py", "a = 2\n")
        code, out = self.hint(commit=old, title=None, verify=None)
        self.assertEqual(code, 4)
        self.assertIn(f"id {old} no longer matches", out)

    def test_failing_pre_commit_hook_passes_through_and_unstages(self) -> None:
        hook = self.root / ".git" / "hooks" / "pre-commit"
        hook.parent.mkdir(parents=True, exist_ok=True)
        hook.write_text("#!/bin/sh\necho hook said no >&2\nexit 7\n", encoding="utf-8")
        hook.chmod(0o755)
        write(self.root, "s/new.py", "c = 1\n")
        code, out = self.hint(commit=self.shown_id())
        self.assertEqual(code, 1, out)  # git's own exit code for a refused commit, not the hook's 7
        self.assertIn("hook said no", out)
        self.assertEqual(self.status(), "?? s/new.py")
        self.assertEqual(git(self.root, "log", "--format=%s"), "base")


@needs_git
class MultiHintRingBuffer(ApplyCase):
    def test_ring_buffer_keeps_last_10_hints_and_legacy_lookup(self) -> None:
        import json
        ids = []
        for i in range(12):
            write(self.root, "s/keep.py", f"a = {i + 2}\n")
            ids.append(self.shown_id())
        stored = commit_apply.load(self.root)
        self.assertEqual((stored["id"], len(stored["hints"])), (ids[-1], 10))
        self.assertEqual(commit_apply.lookup(self.root, ids[0]), {})
        self.assertEqual(commit_apply.lookup(self.root, ids[1]), {})
        self.assertEqual(commit_apply.lookup(self.root, ids[2])["id"], ids[2])
        legacy = {"id": "deadbeef1234", "message": "fix(s): old\n\nVerification: v", "paths": ["s/keep.py"], "staged": False}
        (self.root / ".frontier" / "last_commit.json").write_text(json.dumps(legacy), encoding="utf-8")
        self.assertEqual(commit_apply.lookup(self.root, "deadbeef1234")["id"], "deadbeef1234")

    def test_path_scoped_commit_survives_second_hint_and_unrelated_edit(self) -> None:
        write(self.root, "s/keep.py", "a = 2\n")
        id_a = self.shown_id()
        write(self.root, "s/other.py", "d = 1\n")
        self.assertNotEqual(self.shown_id(), id_a)
        code, out = self.hint(commit=id_a, title=None, verify=None)
        self.assertEqual(code, 0, out)
        self.assertEqual(git(self.root, "show", "--name-only", "--format=", "HEAD"), "s/keep.py")
        self.assertEqual(self.status(), "?? s/other.py")

    def test_path_scoped_commit_leaves_unrelated_staged_file_staged(self) -> None:
        write(self.root, "s/keep.py", "a = 2\n")
        id_a = self.shown_id()
        write(self.root, "s/other.py", "d = 1\n")
        git(self.root, "add", "s/other.py")
        code, out = self.hint(commit=id_a, title=None, verify=None)
        self.assertEqual(code, 0, out)
        self.assertEqual(git(self.root, "show", "--name-only", "--format=", "HEAD"), "s/keep.py")
        self.assertEqual(self.status(), "A  s/other.py")

    def test_path_scoped_commit_refuses_when_hint_own_path_changed(self) -> None:
        write(self.root, "s/keep.py", "a = 2\n")
        id_a = self.shown_id()
        write(self.root, "s/other.py", "d = 1\n")
        self.shown_id()
        write(self.root, "s/keep.py", "a = 3\n")
        code, out = self.hint(commit=id_a, title=None, verify=None)
        self.assertEqual(code, 4, out)
        self.assertIn(f"id {id_a} no longer matches", out)

    def test_staged_hint_commits_only_its_paths_when_unrelated_file_staged(self) -> None:
        write(self.root, "s/keep.py", "a = 2\n")
        git(self.root, "add", "s/keep.py")
        id_a = self.shown_id()
        write(self.root, "s/other.py", "d = 1\n")
        git(self.root, "add", "s/other.py")
        code, out = self.hint(commit=id_a, title=None, verify=None)
        self.assertEqual(code, 0, out)
        self.assertEqual(git(self.root, "show", "--name-only", "--format=", "HEAD"), "s/keep.py")
        self.assertEqual(self.status(), "A  s/other.py")


if __name__ == "__main__":
    import unittest
    unittest.main()
