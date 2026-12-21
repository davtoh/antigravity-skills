#!/usr/bin/env python3
"""The record of the last full `ci --fast`: which runs count, and when it no longer covers the code."""

from __future__ import annotations

import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from _regress_fixtures import SCRIPTS_DIR, RepoCase, commit, needs_git, write
import mini_ci
import mini_ci_record as rec
from test_mini_ci_checks import BAD, OK, parse


@needs_git
class TestFullRunRecord(RepoCase):
    def setUp(self) -> None:
        super().setUp()
        write(self.root, rec.TOOL, "")
        write(self.root, "a.py", "x = 1\n")
        commit(self.root)
        chrome = mock.patch.object(rec, "chrome_version", return_value="Google Chrome 131.0.6778.85")
        chrome.start()  # never start a real browser from these tests
        self.addCleanup(chrome.stop)

    def ci(self, *argv: str, steps: list[list[str]] | None = None) -> int:
        """A real `ci` run whose steps are replaced by trivial commands."""
        config = {"steps": [" ".join(f'"{t}"' for t in s) for s in steps or [OK]]}
        write(self.root, ".diagnostics/mini_ci.json", json.dumps(config))
        with redirect_stdout(io.StringIO()):
            return mini_ci.cmd_ci(parse("--root", str(self.root), *argv))

    def test_full_run_counts_until_code_changes(self) -> None:
        self.assertEqual(rec.status(self.root), "missing")
        self.assertEqual(self.ci("--fast"), 0)
        self.assertEqual(rec.status(self.root), "passed")
        write(self.root, "a.py", "x = 2\n")
        self.assertEqual(rec.status(self.root), "stale")

    def test_committing_the_tested_code_or_editing_the_plan_keeps_it_valid(self) -> None:
        write(self.root, "new.py", "y = 1\n")
        self.ci("--fast")
        write(self.root, ".TODO/plan.md", "- [x] done\n")
        self.assertEqual(rec.status(self.root), "passed")
        commit(self.root)
        self.assertEqual(rec.status(self.root), "passed")

    def test_a_failed_run_replaces_the_pass(self) -> None:
        self.ci("--fast")
        self.assertNotEqual(self.ci("--fast", steps=[BAD]), 0)
        self.assertEqual(rec.status(self.root), "failed")

    def test_partial_runs_are_not_recorded(self) -> None:
        for argv in (["--checks"], ["--dry-run"], ["--skip-lint"], ["--tests", "tests/none.py"]):
            self.ci(*argv)
            self.assertFalse((self.root / rec.RECORD).exists(), argv)

    def test_repo_without_the_tool_gets_no_file(self) -> None:
        (self.root / rec.TOOL).unlink()
        self.ci("--fast")
        self.assertFalse((self.root / rec.RECORD).exists())

    def test_damaged_record_counts_as_missing(self) -> None:
        for text in ("{", "[]", "{}"):
            write(self.root, rec.RECORD.as_posix(), text)
            self.assertEqual(rec.status(self.root), "missing", text)

    def test_full_run_records_and_prints_the_chrome_version(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rec.record(self.root, "state", 0)
        self.assertIn("[mini-ci] Chrome: Google Chrome 131.0.6778.85", buf.getvalue())
        self.assertEqual(json.loads((self.root / rec.RECORD).read_text(encoding="utf-8"))["chrome"], "Google Chrome 131.0.6778.85")

    def test_script_prints_the_status_word(self) -> None:
        self.ci("--fast")
        res = subprocess.run([sys.executable, str(SCRIPTS_DIR / "mini_ci_record.py"), "--root", str(self.root)], capture_output=True, text=True)
        self.assertEqual((res.returncode, res.stdout.strip()), (0, "passed"))

    def test_record_syncs_exit_zero_atomically_over_corrupt_file(self) -> None:
        rec_path = self.root / rec.RECORD
        rec_path.parent.mkdir(parents=True, exist_ok=True)
        rec_path.write_text("{corrupt", encoding="utf-8")
        with mock.patch.object(rec, "code_state", return_value="abc123"), redirect_stdout(io.StringIO()):
            rec.record(self.root, "abc123", 0)
            data = json.loads(rec_path.read_text(encoding="utf-8"))
            self.assertEqual((data["exit_code"], data["state"]), (0, "abc123"))
            self.assertEqual(rec.status(self.root), "passed")
            self.assertEqual(list(rec_path.parent.glob("*.tmp")), [])


class TestChromeVersion(unittest.TestCase):
    """Version lookup with a fake executable: no real browser is started."""

    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.dir, True)

    def version(self, exe: Path, system: str, run: object = None) -> str | None:
        with mock.patch.object(rec, "find_chrome_executable", return_value=str(exe)), \
                mock.patch.object(rec.platform, "system", return_value=system), \
                mock.patch.object(rec.subprocess, "run", side_effect=run or FileNotFoundError("chrome")):
            return rec.chrome_version()

    def test_windows_reads_the_newest_version_folder_and_never_runs_chrome(self) -> None:
        exe = self.dir / "chrome.exe"
        exe.write_text("", encoding="utf-8")
        for name in ("9.0.1.2", "131.0.6778.85", "SetupMetrics"):
            (self.dir / name).mkdir()
        self.assertEqual(self.version(exe, "Windows", run=AssertionError("chrome.exe was started")), "chrome 131.0.6778.85")

    def test_posix_asks_chrome_for_its_version(self) -> None:
        done = subprocess.CompletedProcess([], 0, "Chromium 131.0.6778.85 \n", "")
        self.assertEqual(self.version(self.dir / "chromium", "Linux", run=lambda *a, **k: done), "Chromium 131.0.6778.85")

    def test_no_chrome_is_none(self) -> None:
        self.assertIsNone(self.version(self.dir / "google-chrome", "Linux"))
        self.assertIsNone(self.version(self.dir / "missing.exe", "Windows"))


if __name__ == "__main__":
    unittest.main()
