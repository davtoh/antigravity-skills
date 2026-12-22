"""A resolved observation names the repository its commit is in, not the one that holds the store."""

import importlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
DIAGNOSE = str(SCRIPTS / "diagnose.py")
sys.path.insert(0, str(SCRIPTS))
REMOTE = "https://example.test/team/app.git"


def git(cwd, *args):
    ident = ["-c", "user.email=test@example.test", "-c", "user.name=Test", "-c", "commit.gpgsign=false"]
    return subprocess.run(["git", *ident, *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def make_repo(path, remote=""):
    """Create a repository with one commit and return its short HEAD."""
    path.mkdir(parents=True)
    git(path, "init")
    (path / "a.txt").write_text(path.name + "\n", encoding="utf-8")
    git(path, "add", "a.txt")
    git(path, "commit", "-m", f"init {path.name}")
    if remote:
        git(path, "remote", "add", "origin", remote)
    return git(path, "rev-parse", "--short", "HEAD")


class _Workspace(unittest.TestCase):
    """A project repository and a store in another repository, plus one observation in the store."""

    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name).resolve()
        self.project, self.store = self.root / "project", self.root / "store"
        self.project_head = make_repo(self.project, REMOTE)
        self.store_head = make_repo(self.store)
        self.cli(self.store, "add", "--kind", "element", "--page", "/app/page", "--message", "Save does nothing")

    def cli(self, cwd, *args):
        return subprocess.run([sys.executable, DIAGNOSE, "observations", *args, "--path", str(self.store)], cwd=cwd,
                              capture_output=True, text=True, encoding="utf-8")

    def resolve(self, cwd, *args):
        """Resolve OBS-001 from *cwd*; return (process, stored entry)."""
        done = self.cli(cwd, "resolve", "--id", "OBS-001", "--resolution", "fixed", *args)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return done, json.loads(self.cli(self.store, "show", "--id", "OBS-001", "--json").stdout)


class ResolveRepoTests(_Workspace):
    def test_current_folder_repo_wins_over_the_store(self):
        self.assertNotEqual(self.project_head, self.store_head)
        done, entry = self.resolve(self.project)
        self.assertEqual(entry["base_commit"], f"pending:{self.project_head}")
        self.assertEqual(entry["commit_repo"], REMOTE)
        self.assertEqual(done.stderr, "")
        self.assertIn(f"commit_repo: {REMOTE}", self.cli(self.store, "show", "--id", "OBS-001").stdout)

    def test_repo_option_wins_over_the_current_folder(self):
        _, entry = self.resolve(self.store, "--repo", str(self.project))
        self.assertEqual((entry["base_commit"], entry["commit_repo"]), (f"pending:{self.project_head}", REMOTE))

    def test_store_repo_is_the_last_choice(self):
        plain = self.root / "plain"
        plain.mkdir()
        _, entry = self.resolve(plain)
        self.assertEqual((entry["base_commit"], entry["commit_repo"]), (f"pending:{self.store_head}", "store"))

    def test_known_commit_has_no_warning(self):
        done, entry = self.resolve(self.project, "--commit", self.project_head)
        self.assertEqual((entry["linked_commit"], entry["commit_repo"]), (self.project_head, REMOTE))
        self.assertEqual(done.stderr, "")

    def test_unknown_commit_is_recorded_with_a_warning(self):
        done, entry = self.resolve(self.project, "--commit", "deadbeef", "--json")
        self.assertEqual((entry["linked_commit"], entry["commit_repo"]), ("deadbeef", REMOTE))
        self.assertIn("deadbeef", done.stderr)
        self.assertIn(REMOTE, done.stderr)
        json.loads(done.stdout)

    def test_repo_option_that_is_no_repository_warns_and_does_not_guess(self):
        plain = self.root / "plain"
        plain.mkdir()
        done, entry = self.resolve(self.project, "--repo", str(plain), "--commit", "abc123")
        self.assertEqual((entry["linked_commit"], entry["commit_repo"]), ("abc123", ""))
        self.assertIn("--repo", done.stderr)


class NoGitTests(unittest.TestCase):
    def setUp(self):
        self.mod = importlib.import_module("observation_commit_repo")
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.plain = Path(td.name).resolve()

    def test_not_a_git_folder(self):
        meta, warnings = self.mod.commit_meta(self.plain, None, "abc123", None, cwd=self.plain)
        self.assertEqual(meta, {"base_commit": None, "commit_repo": ""})
        self.assertEqual(warnings, [])

    def test_git_missing(self):
        with mock.patch.object(self.mod.subprocess, "run", side_effect=FileNotFoundError("git")):
            meta, warnings = self.mod.commit_meta(self.plain, None, None, None, cwd=self.plain)
        self.assertEqual(meta, {"base_commit": None, "commit_repo": ""})
        self.assertEqual(warnings, [])


class CleanRemoteTests(unittest.TestCase):
    def test_credentials_and_local_paths_never_stay(self):
        clean = importlib.import_module("observation_commit_repo").clean_remote
        rows = {
            REMOTE: REMOTE,
            "https://someone:s3cret@example.test/team/app.git": REMOTE,
            "https://s3cret@example.test:8443/team/app.git": "https://example.test:8443/team/app.git",
            "https://some@one:s3cret@example.test/team/app.git": REMOTE,
            "https://example.test/team/app.git?private_token=s3cret#x": REMOTE,
            "ssh://git@example.test/team/app.git": "ssh://example.test/team/app.git",
            "git@example.test:team/app.git": "example.test:team/app.git",
            "/home/someone/work/app.git": "app",
            "file:///home/someone/work/app.git": "app",
            "../app/": "app",
            "C:\\work\\someone\\app": "app",
            "C:/work/someone/app.git": "app",
            "": "",
        }
        for raw, expected in rows.items():
            with self.subTest(raw=raw):
                self.assertEqual(clean(raw), expected)


if __name__ == "__main__":
    unittest.main()
