#!/usr/bin/env python3
"""`advance` runs the quick Checks every time and asks for the full run only on the last milestone."""

import contextlib
import io
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import plan_checks
import plan_engine

PLAN = "# P\n\n## Milestone 1: A\n\n- [ ] **a.py**: do\n\n## Milestone 2: B\n\n- [ ] **b.py**: do\n"
ASK = "FULL RUN NEEDED"
# Stand-ins for the repo's own scripts: they log the call, then print and exit as the test asks.
DIAGNOSE = """import pathlib, sys
with open('calls.txt', 'a') as fh:
    fh.write(' '.join(sys.argv[1:]) + '|' + str('[x]' in pathlib.Path('.TODO/p.md').read_text()) + '\\n')
print({text!r})
sys.exit({code})
"""

# The real push_status.py with a fixed `gh` answer, so `next` is tested against what it really prints.
REAL_STATUS = """import sys
sys.path.insert(0, {scripts!r})
import push_status
push_status._gh_runs = lambda *_: {runs!r}
sys.exit(push_status.main(sys.argv[1:]))
"""


class _AdvanceTiersBase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self._write(".TODO/p.md", PLAN)

    def _write(self, rel: str, text: str) -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")

    def tools(self, code: int = 0, text: str = "all good", full: str = "missing") -> None:
        self._write("system-diagnostics/scripts/diagnose.py", DIAGNOSE.format(text=text, code=code))
        self._write("system-diagnostics/scripts/mini_ci_record.py", f"print({full!r})\n")

    def advance(self, milestone: int) -> str:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(plan_engine.main(["advance", "p", "--milestone", str(milestone)], root=self.root), 0)
        self.assertIn(f"Advanced Milestone {milestone}", out.getvalue())
        return out.getvalue()


class TestAdvanceTiers(_AdvanceTiersBase):
    def test_checks_run_on_every_advance_before_the_plan_changes(self) -> None:
        self.tools()
        self.assertIn("Checks passed", self.advance(1))
        self.assertIn("Checks passed", self.advance(2))
        calls = (self.root / "calls.txt").read_text().splitlines()
        self.assertEqual(calls, ["ci --root . --checks|False", "ci --root . --checks|True"])

    def test_full_run_is_requested_only_on_the_last_milestone(self) -> None:
        self.tools()
        self.assertNotIn(ASK, self.advance(1))
        out = self.advance(2)
        self.assertIn(ASK, out)
        self.assertIn("diagnose.py ci --root . --fast", out)

    def test_each_record_state_gets_its_own_answer(self) -> None:
        self.advance(1)
        for state, expected in (("stale", "different code"), ("failed", "FAILED"), ("surprise", "could not tell")):
            self.tools(full=state)
            out = self.advance(2)
            self.assertIn(ASK, out)
            self.assertIn(expected, out)
        self.tools(full="passed")
        out = self.advance(2)
        self.assertNotIn(ASK, out)
        self.assertIn("passed on this code", out)

    def test_findings_are_printed_and_do_not_block(self) -> None:
        self.tools(code=1, text="| high | budget | too long |")
        out = self.advance(1)
        self.assertIn("| high | budget | too long |", out)
        self.assertIn("CHECKS FAILED", out)
        self.assertNotIn("Checks passed", out)

    def test_a_skipped_regress_check_stays_visible_on_a_pass(self) -> None:
        self.tools(text="noise\n  [regress-audit] UNVERIFIED, not run: no base")
        out = self.advance(1)
        self.assertIn("UNVERIFIED, not run: no base", out)
        self.assertNotIn("noise", out)


class TestAdvanceTierFallbacks(_AdvanceTiersBase):
    def test_checks_timeout_default_is_300_and_env_overridable(self) -> None:
        self.assertEqual(plan_checks._TIMEOUT, 300)
        with mock.patch.dict("os.environ", {"PLAN_CHECKS_TIMEOUT": "420"}, clear=False):
            self.assertEqual(plan_checks._checks_timeout(), 420.0)
        with mock.patch.dict("os.environ", {"PLAN_CHECKS_TIMEOUT": "bad"}, clear=False):
            self.assertEqual(plan_checks._checks_timeout(), 300.0)

    def test_checks_that_hang_are_unverified(self) -> None:
        self.tools()
        self._write("system-diagnostics/scripts/diagnose.py", "import time\ntime.sleep(60)\n")
        with mock.patch.object(plan_checks, "_TIMEOUT", 0.5):
            out = self.advance(1)
        self.assertIn("CHECKS UNVERIFIED", out)
        self.assertNotIn("Checks passed", out)

    def test_unchecked_commits_are_reported_on_every_advance(self) -> None:
        self.tools()
        self._write("system-diagnostics/scripts/push_status.py", "print('GitHub CI: 6 commit(s) not checked')\n")
        for milestone in (1, 2):
            self.assertIn("[plan_engine] GitHub CI: 6 commit(s) not checked", self.advance(milestone))
        self._write("system-diagnostics/scripts/push_status.py", "raise SystemExit(3)\n")
        self.assertIn("GitHub CI: UNVERIFIED", self.advance(2))

    def test_repo_without_the_tools_still_advances_silently(self) -> None:
        for milestone in (1, 2):
            out = self.advance(milestone)
            self.assertNotIn("Checks", out)
            self.assertNotIn(ASK, out)

    def test_repo_with_an_older_copy_of_the_tools_still_advances(self) -> None:
        self.tools()
        (self.root / "system-diagnostics/scripts/mini_ci_record.py").unlink()
        self.advance(1)
        self.assertNotIn(ASK, self.advance(2))


class TestNextShowsARedBranch(_AdvanceTiersBase):
    def next(self, *flags: str) -> str:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(plan_engine.main(["next", "p", *flags], root=self.root), 0)
        self.assertIn("a.py", out.getvalue())
        return out.getvalue()

    def push_status(self, body: str) -> None:
        self._write("system-diagnostics/scripts/push_status.py", body)

    def test_the_red_run_is_printed_with_its_id(self) -> None:
        self.push_status("import sys\nprint('WARNING: run 4242 FAILED', *sys.argv[1:])\n")
        self.assertIn("[plan_engine] WARNING: run 4242 FAILED --root . --red-only", self.next())

    def test_a_slow_or_broken_status_never_delays_or_fails_next(self) -> None:
        self.push_status("import time\ntime.sleep(60)\n")
        with mock.patch.object(plan_checks, "_RED_TIMEOUT", 0.5):
            start = time.monotonic()
            self.assertNotIn("GitHub", self.next())
        self.assertLess(time.monotonic() - start, 20)
        self.push_status("print('Traceback')\nraise SystemExit(3)\n")
        self.assertNotIn("Traceback", self.next())

    def test_quiet_without_the_script_and_json_stays_json(self) -> None:
        self.assertNotIn("GitHub", self.next())
        self.push_status("print('WARNING: run 4242 FAILED')\n")
        self.assertNotIn("4242", self.next("--json"))

    def git(self, *args: str) -> str:
        identity = ["-c", "user.name=T", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
        return subprocess.run(["git", *identity, *args], cwd=self.root, check=True, capture_output=True, text=True).stdout.strip()

    def fake_github(self, *runs: tuple[int, str], problem: str = "") -> None:
        """Failed runs as ``(id, sha)``, newest first, or the reason ``gh`` gives no answer."""
        answer = problem or [
            {"databaseId": i, "headSha": sha, "conclusion": "failure", "status": "completed", "createdAt": f"2026-01-{i:02d}"} for i, sha in runs]
        scripts = SCRIPTS.parents[1] / "system-diagnostics" / "scripts"
        self.push_status(REAL_STATUS.format(scripts=str(scripts), runs=answer))

    @unittest.skipUnless(shutil.which("git"), "git not available")
    def test_an_explained_run_is_one_line_until_a_newer_run_fails(self) -> None:
        self._write(".github/workflows/ci.yml", "on: push\n")
        self.git("init", "-q", "-b", "main")
        for message in ("red", "fix"):
            self.git("add", "-A")
            self.git("commit", "-q", "--allow-empty", "-m", message)
        red, fix = self.git("rev-parse", "HEAD~1"), self.git("rev-parse", "HEAD")
        self._write(".diagnostics/ci_explained.json", f'{{"7": "{fix}"}}')
        with mock.patch.object(plan_checks, "_RED_TIMEOUT", 60):
            self.fake_github((7, red))
            line = next(ln for ln in self.next().splitlines() if "GitHub" in ln)
            for part in ("run 7", fix[:10], "not confirmed until pushed"):
                self.assertIn(part, line)
            self.assertNotIn("WARNING", line)
            self.fake_github((8, fix), (7, red))
            self.assertIn("WARNING: the last GitHub run 8", self.next())
            self.fake_github(problem="gh is not installed")
            self.assertNotIn("GitHub", self.next())


if __name__ == "__main__":
    unittest.main()
