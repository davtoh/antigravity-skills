"""`diagnose.py audit` neither reads nor imports what git ignores, and still audits everything else."""

import argparse
import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import audit_stages  # noqa: E402
import git_files  # noqa: E402
import static_auditor  # noqa: E402

LONG = "A = 1\n" * 400  # over the 350-line budget, so an audit that reads the file reports it


class _Repo(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name).resolve()

    def git(self, *args, cwd=None):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.test", *args], cwd=cwd or self.root,
                       check=True, capture_output=True)

    def write(self, rel, text=LONG):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def flagged(self, target=None):
        """Files a whole audit (no type checkers) reports, relative to the repository."""
        args = argparse.Namespace(typecheck=False)
        with contextlib.redirect_stderr(io.StringIO()):
            issues = static_auditor.run_audit_report(target or self.root, sys.executable, args)[1]["issues"]
        return sorted({Path(i["file"]).relative_to(self.root).as_posix() for i in issues})


class AuditSkipsIgnored(_Repo):
    def setUp(self):
        super().setUp()
        self.git("init", "-q")
        self.write(".gitignore", "private_notes/\n")

    def test_ignored_folder_is_neither_read_nor_imported(self):
        self.write("tracked_ga.py")
        self.git("add", "-A")
        self.write("untracked_ga.py")
        self.write("private_notes/mine_ga.py", LONG + "import pathlib\npathlib.Path(__file__).with_name('ran').touch()\n")
        self.assertEqual(self.flagged(), ["tracked_ga.py", "untracked_ga.py"])
        self.assertFalse((self.root / "private_notes" / "ran").exists(), "an ignored module was imported")

    def test_subfolder_target(self):
        self.write("pkg/kept_gb.py")
        self.write("pkg/private_notes/mine_gb.py")
        self.assertEqual(self.flagged(self.root / "pkg"), ["pkg/kept_gb.py"])

    def test_ignored_folder_or_file_named_as_the_target_is_audited(self):
        path = self.write("private_notes/deep/mine_gc.py")
        for target in (path.parent, path):
            self.assertEqual(self.flagged(target), ["private_notes/deep/mine_gc.py"])

    def test_folder_with_only_ignored_files_has_nothing_to_audit(self):
        self.write("pkg/private_notes/mine_gd.py")
        self.assertEqual(self.flagged(self.root / "pkg"), [])

    def test_nested_repository_is_still_audited(self):
        self.write("vendored/inner_ge.py")
        self.git("init", "-q", cwd=self.root / "vendored")
        self.git("add", "-A", cwd=self.root / "vendored")
        self.git("commit", "-qm", "x", cwd=self.root / "vendored")
        self.assertEqual(self.flagged(), ["vendored/inner_ge.py"])

    def test_names_outside_ascii_are_kept(self):
        self.write("cafe\u0301_gf.py")  # decomposed: git lists the composed form on macOS
        self.assertEqual(len(self.flagged()), 1)

    def test_git_lists_the_files_once_per_audit(self):
        self.write("one_gg.py")
        with mock.patch.object(git_files, "git", wraps=git_files.git) as calls:
            self.flagged()
        self.assertEqual([c.args[1] for c in calls.call_args_list], ["ls-files"])


class AuditWithoutGit(_Repo):
    def test_outside_a_repository_and_without_git_nothing_changes(self):
        self.write(".gitignore", "private_notes/\n")
        self.write("private_notes/mine_gh.py")
        self.write("node_modules/dep_gh.py")
        self.assertEqual(self.flagged(), ["private_notes/mine_gh.py"])
        self.git("init", "-q")
        with mock.patch.dict(os.environ, {"PATH": ""}):
            self.assertEqual(self.flagged(), ["private_notes/mine_gh.py"])


class MypyFlag(_Repo):
    def test_only_a_mypy_that_knows_the_flag_gets_it(self):
        for version, expected in (("mypy 1.15.0 (compiled: yes)", []), ("mypy 1.16.0 (compiled: yes)", ["--exclude-gitignore"]),
                                  ("mypy 2.5.0", ["--exclude-gitignore"]), ("ruff 0.14.0", []), ("", [])):
            self.assertEqual(audit_stages._gitignore_flag(version, self.root), expected, version)

    def test_ignored_target_does_not_get_it(self):
        self.git("init", "-q")
        self.write(".gitignore", "private_notes/\n")
        self.write("private_notes/mine_gi.py")
        self.assertEqual(audit_stages._gitignore_flag("mypy 2.5.0", self.root / "private_notes"), [])


if __name__ == "__main__":
    unittest.main()
