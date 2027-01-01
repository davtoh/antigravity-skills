"""Tests for how ``plan_verify`` runs a command: Windows ``sh <path>/py.sh`` normalization, and wide test runs in parallel parts."""

import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import plan_engine  # noqa: E402
import plan_milestone_verify as pmv  # noqa: E402
import plan_verify  # noqa: E402
import plan_verify_parallel as pvp  # noqa: E402

DIAGNOSTICS = SCRIPTS_DIR.parent.parent / "system-diagnostics" / "scripts"
RUNNER = "system-diagnostics/scripts/mini_ci_parallel.py"
PASS = "import unittest\nclass T(unittest.TestCase):\n    def test_a(self): pass\n    def test_b(self): pass\n"
FAIL = "import unittest\nclass T(unittest.TestCase):\n    def test_a(self): self.fail('really broken')\n"
FLAKY = """import pathlib, unittest
class T(unittest.TestCase):
    def test_a(self):
        seen = pathlib.Path(__file__).with_suffix(".seen")
        first = not seen.exists()
        seen.touch()
        self.assertFalse(first, "fails the first time")
"""
WIDE = 'python -m unittest discover -s t/tests -p "test_*.py"'


class TestNormalizeVerifyWindows(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve()

    def test_rewrites_leading_sh_py_sh_to_py_cmd_on_windows(self) -> None:
        cmd = "sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast"
        with mock.patch.object(plan_verify.os, "name", "nt"):
            got = plan_verify._normalize_verify_cmd(cmd, self.root)
        self.assertEqual(
            got,
            r"frontier-architect\scripts\py.cmd system-diagnostics/scripts/diagnose.py ci --root . --fast",
        )

    def test_rewrites_quoted_sh_py_sh_on_windows(self) -> None:
        cmd = 'sh "frontier-architect/scripts/py.sh" -m unittest discover -s frontier-architect/tests'
        with mock.patch.object(plan_verify.os, "name", "nt"):
            got = plan_verify._normalize_verify_cmd(cmd, self.root)
        self.assertEqual(
            got,
            r'"frontier-architect\scripts\py.cmd" -m unittest discover -s frontier-architect/tests',
        )

    def test_expands_home_in_sh_py_sh_on_windows(self) -> None:
        cmd = 'sh "$HOME/.gemini/config/skills/frontier-architect/scripts/py.sh" -m unittest discover -s tests'
        with mock.patch.object(plan_verify.os, "name", "nt"), mock.patch.dict(plan_verify.os.environ, {"HOME": r"C:\Users\Test"}):
            got = plan_verify._normalize_verify_cmd(cmd, self.root)
        self.assertEqual(
            got,
            r'"C:\Users\Test\.gemini\config\skills\frontier-architect\scripts\py.cmd" -m unittest discover -s tests',
        )

    def test_leaves_non_py_sh_and_posix_unchanged(self) -> None:
        other = "sh scripts/other.sh --flag"
        py_cmd = "sh frontier-architect/scripts/py.sh -m unittest"
        with mock.patch.object(plan_verify.os, "name", "nt"):
            self.assertEqual(plan_verify._normalize_verify_cmd(other, self.root), other)
        with mock.patch.object(plan_verify.os, "name", "posix"):
            self.assertEqual(plan_verify._normalize_verify_cmd(py_cmd, self.root), py_cmd)


@unittest.skipUnless((DIAGNOSTICS / "mini_ci_parallel.py").is_file(), "system-diagnostics is not installed beside this skill")
class TestWideVerifierRunsInParts(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        scripts = self.root / "system-diagnostics" / "scripts"
        scripts.mkdir(parents=True)
        for source in DIAGNOSTICS.glob("mini_ci*.py"):
            shutil.copy(source, scripts)
        self.write("t/tests/test_one.py", PASS)
        self.write("t/tests/test_two.py", PASS)

    def write(self, rel: str, text: str) -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")

    def verify(self, command: str = WIDE) -> tuple[int, str]:
        self.write(".TODO/demo.md", f"# Demo\n\n## Milestone 1: Do\n\n- [ ] **x.py**: do\n\nVerifier: `{command}`\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = plan_engine.main(["verify", "demo"], root=self.root)
        return code, out.getvalue()

    def recorded(self) -> tuple[dict, dict]:
        base = self.root / ".frontier"
        return (json.loads((base / "plans/demo/verify.json").read_text(encoding="utf-8"))["1"],
                json.loads((base / "state.json").read_text(encoding="utf-8"))["verification_baseline"])

    def test_wide_run_is_split_and_the_plans_own_command_is_recorded(self) -> None:
        code, out = self.verify()
        self.assertEqual(code, 0, out)
        self.assertIn("in parallel parts", out)
        self.assertIn("[mini-ci] TOTAL: 4 passed, 0 failed", out)
        result, baseline = self.recorded()
        self.assertEqual((result["command"], result["exit_code"]), (WIDE, 0))
        self.assertEqual((baseline["command"], baseline["passed_tests"]), (WIDE, 4))

    def test_a_failing_file_fails_the_run_and_is_shown(self) -> None:
        self.write("t/tests/test_two.py", FAIL)
        code, out = self.verify()
        self.assertNotEqual(code, 0)
        self.assertIn("really broken", out)
        self.assertNotEqual(self.recorded()[0]["exit_code"], 0)

    def test_a_file_that_passes_only_alone_is_recorded_as_flaky(self) -> None:
        self.write("t/tests/test_two.py", FLAKY)
        code, out = self.verify()
        self.assertEqual(code, 0, out)
        result = self.recorded()[0]
        self.assertEqual((result["exit_code"], result["flaky"]), (0, ["t/tests/test_two.py"]))
        self.assertEqual(pmv.verification_text(result), f"{WIDE} (exit 0, flaky: t/tests/test_two.py)")

    def test_a_clean_run_records_no_flaky_file_and_replaces_a_flaky_one(self) -> None:
        self.write("t/tests/test_two.py", FLAKY)
        self.verify()
        self.assertTrue(self.recorded()[0]["flaky"])
        code, out = self.verify()
        self.assertEqual(code, 0, out)
        result = self.recorded()[0]
        self.assertEqual(result["flaky"], [])
        self.assertEqual(pmv.verification_text(result), f"{WIDE} (exit 0)")

    def test_runs_as_written_without_the_script(self) -> None:
        (self.root / RUNNER).unlink()
        code, out = self.verify()
        self.assertEqual(code, 0, out)
        self.assertNotIn("in parallel parts", out)
        self.assertEqual(self.recorded()[1]["passed_tests"], 4)

    def test_the_launcher_is_kept_and_several_suites_share_one_run(self) -> None:
        self.write("u/tests/test_three.py", PASS)
        launch = "sh a/py.sh -m unittest discover"
        expected = f'sh a/py.sh {RUNNER} --root . "t/tests/test_*.py" "u/tests/test_t*.py"'
        for joint in ("; ", " && "):
            command = f'{launch} -s t/tests -p "test_*.py"{joint}{launch} -p "test_t*.py" -s u/tests -v'
            self.assertEqual(pvp.parallel_command(command, self.root), expected)

    def test_a_launcher_path_with_spaces_stays_quoted(self) -> None:
        got = pvp.parallel_command('sh "my dir/py.sh" -m unittest discover -s t/tests -p "test_*.py"', self.root)
        self.assertEqual(got, f'sh "my dir/py.sh" {RUNNER} --root . "t/tests/test_*.py"')

    def test_other_commands_stay_as_written(self) -> None:
        self.write("nested/tests/test_top.py", PASS)
        self.write("nested/tests/pkg/test_deep.py", PASS)
        for command in ('python -m unittest discover -s t/tests -p "test_one.py"', 'python -m unittest discover -s t/tests -p "test_none*.py"',
                        'python -m unittest discover -s nested/tests -p "test_*.py"', f"{WIDE}; python other.py", f"{WIDE} && ls",
                        f"{WIDE} || true", f"{WIDE} > out.txt", f"{WIDE} | cat", f"{WIDE} -k one", f"{WIDE} -t .", f"{WIDE}; sh a/py.sh {WIDE[7:]}",
                        "python -m unittest discover -s t/tests", "pytest t/tests", "python -m unittest t.tests.test_one", f"$(echo) {WIDE}",
                        'python -m unittest discover -s "t/tests', ""):
            self.assertEqual(pvp.parallel_command(command, self.root), command)


class TestFlakyFiles(unittest.TestCase):
    def test_flaky_files_are_read_from_every_output_and_named_once(self) -> None:
        line = "  FLAKY a/tests/test_x.py: failed, then passed alone. First log: .diagnostics/x.log\n"
        self.assertEqual(pvp.flaky_files("ok\n" + line, line + line.replace("test_x", "test_y")),
                         ["a/tests/test_x.py", "a/tests/test_y.py"])
        self.assertEqual(pvp.flaky_files("[mini-ci] TOTAL: 4 passed, 0 failed, 0 skipped, 0 flaky files", ""), [])


if __name__ == "__main__":
    unittest.main()
