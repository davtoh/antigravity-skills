#!/usr/bin/env python3
"""Tests for ``pr_description`` --branch/--copy and ``expose_cli`` shim generation."""

import argparse
import io
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import expose_cli
import pr_description


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=str(root), check=True, capture_output=True)


class PrDescriptionFlagsTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp()).resolve()
        _git(self.root, "init", "-q", "-b", "main")
        _git(self.root, "config", "user.email", "t@example.com")
        _git(self.root, "config", "user.name", "t")
        (self.root / "a.txt").write_text("a")
        _git(self.root, "add", ".")
        _git(self.root, "commit", "-q", "-m", "base commit")
        _git(self.root, "checkout", "-q", "-b", "feat/one")
        (self.root / "b.txt").write_text("b")
        _git(self.root, "add", ".")
        _git(self.root, "commit", "-q", "-m", "feature commit")
        _git(self.root, "checkout", "-q", "main")  # HEAD is main; target is feat/one

    def test_head_describes_target_ref_not_checked_out(self):
        out = pr_description.build_pr_description(self.root, head="feat/one", base="main")
        self.assertEqual(out["branch"], "feat/one")
        self.assertEqual(len(out["commits"]), 1)
        self.assertIn("feature commit", out["commits"][0])
        self.assertIn("b.txt", out["markdown"])

    def test_unknown_head_returns_error_code(self):
        args = argparse.Namespace(path=str(self.root), head="nope/missing")
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(pr_description.cmd_changelog_pr_description(args), 2)
        self.assertIn("unknown head ref", err.getvalue())

    def test_copy_flag_invokes_clipboard(self):
        args = argparse.Namespace(path=str(self.root), head="feat/one", base="main", copy=True)
        with patch.object(pr_description, "copy_to_clipboard", return_value=True) as cp, redirect_stdout(io.StringIO()):
            self.assertEqual(pr_description.cmd_changelog_pr_description(args), 0)
        self.assertIn("feature commit", cp.call_args[0][0])

    def test_copy_without_tool_exits_nonzero(self):
        args = argparse.Namespace(path=str(self.root), head="HEAD", copy=True)
        with patch.object(pr_description, "copy_to_clipboard", return_value=False), \
                redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(pr_description.cmd_changelog_pr_description(args), 1)


class ExposeCliTest(unittest.TestCase):
    def setUp(self):
        self.bin = Path(tempfile.mkdtemp()).resolve() / "bin"

    def test_render_posix_shim_targets_launcher(self):
        text = expose_cli.render_shim("pr-desc", windows=False)
        self.assertIsNotNone(text)
        self.assertIn(expose_cli.MARKER, text)
        self.assertIn("py.sh", text)
        self.assertIn("pr-description", text)

    def test_install_idempotent_and_executable(self):
        first = expose_cli.install(self.bin, windows=False)
        self.assertEqual(first["diagnose"], "written")
        shim = self.bin / "diagnose"
        if os.name != "nt":
            self.assertTrue(shim.stat().st_mode & 0o100)
        second = expose_cli.install(self.bin, windows=False)
        self.assertEqual(second["diagnose"], "skipped (installed)")

    def test_foreign_file_never_overwritten(self):
        self.bin.mkdir(parents=True)
        (self.bin / "diagnose").write_text("#!/bin/sh\necho mine\n")
        out = expose_cli.install(self.bin, windows=False)
        self.assertEqual(out["diagnose"], "skipped (foreign-file)")
        self.assertIn("mine", (self.bin / "diagnose").read_text())
        self.assertEqual(expose_cli.uninstall(self.bin, windows=False).get("diagnose"), None)

    def test_uninstall_removes_only_ours(self):
        expose_cli.install(self.bin, windows=False)
        removed = expose_cli.uninstall(self.bin, windows=False)
        self.assertEqual(removed["pr-desc"], "removed")
        self.assertFalse((self.bin / "pr-desc").exists())

    def test_windows_shims_use_cmd_extension(self):
        out = expose_cli.install(self.bin, windows=True)
        self.assertEqual(out["mini-ci"], "written")
        self.assertTrue((self.bin / "mini-ci.cmd").is_file())

    def test_cmd_expose_inspect_does_not_write(self):
        args = argparse.Namespace(bin_dir=str(self.bin), install=False, uninstall=False, git_alias=False, json=True)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(expose_cli.cmd_expose(args), 0)
        self.assertFalse(self.bin.exists())

    def test_curated_allowlist_and_four_gate_policy(self):
        expected = {"diagnose", "pr-desc", "mini-ci", "arch-map", "transcript-audit", "plan-status", "repo-brief", "commit-hint", "plan-doctor"}
        self.assertEqual(set(expose_cli.SHIMS), expected)
        self.assertIn("4-Gate Exposure Allowlist Policy", expose_cli.__doc__ or "")
        for name in ("repo-brief", "commit-hint", "plan-doctor"):
            self.assertIsNotNone(expose_cli.render_shim(name, windows=False))

    def test_git_aliases_include_basic_workflows(self):
        self.assertEqual(expose_cli.GIT_ALIASES, ("pr-desc", "plan-status", "repo-brief", "commit-hint"))
        calls = []
        fake_res = argparse.Namespace(returncode=0, stderr="")
        with patch.object(expose_cli.subprocess, "run", side_effect=lambda cmd, **kw: calls.append(cmd) or fake_res):
            out = expose_cli.set_git_alias(self.bin, windows=False)
        self.assertEqual(set(out), set(expose_cli.GIT_ALIASES))
        self.assertTrue(all(v == "alias set" for v in out.values()))
        self.assertEqual([c[3] for c in calls], [f"alias.{a}" for a in expose_cli.GIT_ALIASES])

    def test_add_to_path_posix_idempotent(self):
        with tempfile.TemporaryDirectory() as home_tmp:
            home = Path(home_tmp)
            with patch.object(expose_cli.Path, "home", return_value=home), \
                    patch.object(expose_cli, "_on_path", return_value=False):
                first = expose_cli.add_to_path(self.bin, windows=False)
                second = expose_cli.add_to_path(self.bin, windows=False)
            self.assertIn("added to", first)
            self.assertIn("already referenced", second)
            profile_text = (home / ".profile").read_text(encoding="utf-8")
            self.assertEqual(profile_text.count(expose_cli.MARKER), 1)



if __name__ == "__main__":
    unittest.main()
