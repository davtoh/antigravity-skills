"""Real-process checks that `audit-brief` sources are readable: `audit --json` stdout and the git section."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import audit_brief
import brief_compact
import brief_sections as sec


class AuditJsonStdoutTests(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.ws = Path(self._td.name).resolve()
        (self.ws / "mod.py").write_text("def one() -> int:\n    return 1\n", encoding="utf-8")

    def test_audit_json_stdout_is_only_json_and_stages_go_to_stderr(self):
        proc = subprocess.run(
            [sys.executable, str(SCRIPTS / "diagnose.py"), "audit", "--json", "--path", str(self.ws)],
            cwd=str(self.ws), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
        )
        self.assertEqual(json.loads(proc.stdout)["target"], str(self.ws))
        for stage in ("ruff", "mypy", "smells"):
            self.assertIn(f"[stage] {stage}", proc.stderr)

    def test_module_that_prints_or_exits_on_import_does_not_break_the_audit(self):
        (self.ws / "a_exits.py").write_text("import sys\nprint('noise')\nsys.exit(2)\n", encoding="utf-8")
        by = {s["key"]: s for s in audit_brief.build(self.ws)["sections"]}
        self.assertEqual(by["audit"]["status"], "ok", by["audit"]["lines"])

    def test_audit_brief_has_an_ok_audit_section(self):
        by = {s["key"]: s for s in audit_brief.build(self.ws)["sections"]}
        self.assertEqual(by["audit"]["status"], "ok", by["audit"]["lines"])
        self.assertIsInstance(by["audit"]["data"]["findings"], int)


@unittest.skipUnless(shutil.which("git"), "git not installed")
class GitSectionTests(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.ws = Path(self._td.name).resolve()

    def _git(self, *args):
        ident = {f"GIT_{role}_{k}": v for role in ("AUTHOR", "COMMITTER") for k, v in (("NAME", "t"), ("EMAIL", "t@example.com"))}
        env = {**os.environ, **ident, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        subprocess.run(["git", *args], cwd=str(self.ws), env=env, check=True, capture_output=True)

    def _init(self):
        self._git("init", "-q")
        self._git("symbolic-ref", "HEAD", "refs/heads/trunk")

    def test_fresh_repository_reports_no_commits_yet(self):
        self._init()
        (self.ws / "new.txt").write_text("x", encoding="utf-8")
        section = sec.git(self.ws, {})
        self.assertEqual(section["lines"], ["branch: trunk", "no commits yet", "working tree: 0 modified, 1 untracked"])
        self.assertEqual(section["data"], {"branch": "trunk", "untracked": 1, "modified": 0})
        self.assertIn("trunk", brief_compact.build(self.ws))

    def test_repository_with_a_commit_is_unchanged(self):
        self._init()
        self._git("commit", "-q", "--allow-empty", "-m", "first")
        self.assertEqual(sec.git(self.ws, {})["lines"], ["branch: trunk", "no upstream configured", "working tree: clean"])

    def test_plain_directory_is_still_not_a_repository(self):
        with self.assertRaisesRegex(sec.SectionUnavailable, "not a git repository"):
            sec.git(self.ws, {})


if __name__ == "__main__":
    unittest.main()
