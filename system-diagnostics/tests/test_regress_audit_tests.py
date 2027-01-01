#!/usr/bin/env python3
"""Test-command discovery ladder (D6)."""

import json
import shutil
import tempfile
import unittest
from pathlib import Path

import _regress_fixtures  # noqa: F401  (puts scripts/ on sys.path)
import regress_audit
import regress_profile as rp
import regress_worktree as wt


class TestDiscovery(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.root, True)

    def test_pyproject_pytest(self) -> None:
        (self.root / "pyproject.toml").write_text("[tool.pytest.ini_options]\n", encoding="utf-8")
        found = rp.discover_test_command(self.root)
        self.assertEqual(found["source"], "pyproject.toml/pytest")
        self.assertIn("pytest", found["command"])

    def test_package_json_without_test_script_is_skipped(self) -> None:
        (self.root / "package.json").write_text(json.dumps({"scripts": {"build": "x"}}), encoding="utf-8")
        self.assertEqual(rp.discover_test_command(self.root)["status"], "UNVERIFIED")
        (self.root / "package.json").write_text(json.dumps({"scripts": {"test": "jest"}}), encoding="utf-8")
        self.assertEqual(rp.discover_test_command(self.root)["command"][:2], ["npm", "test"])

    def test_default_npm_placeholder_is_ignored(self) -> None:
        placeholder = 'echo "Error: no test specified" && exit 1'
        (self.root / "package.json").write_text(json.dumps({"scripts": {"test": placeholder}}), encoding="utf-8")
        self.assertIsNone(rp.discover_test_command(self.root)["command"])

    def test_makefile_requires_test_target(self) -> None:
        (self.root / "Makefile").write_text("build:\n\techo hi\n", encoding="utf-8")
        self.assertIsNone(rp.discover_test_command(self.root)["command"])
        (self.root / "Makefile").write_text("test:\n\techo hi\n", encoding="utf-8")
        self.assertEqual(rp.discover_test_command(self.root)["command"], ["make", "test"])

    def test_agents_md_verification_commands(self) -> None:
        text = "## 4. Verification Commands\n```bash\n# comment\nsh tools/run.py ci --fast  # inline\n```\n"
        (self.root / "AGENTS.md").write_text(text, encoding="utf-8")
        found = rp.discover_test_command(self.root)
        self.assertEqual(found["source"], "AGENTS.md Verification Commands")
        self.assertEqual(found["command"][1:], ["tools/run.py", "ci", "--fast"])

    def test_agents_md_unwraps_py_sh(self) -> None:
        import sys
        text = "## 4. Verification Commands\n```bash\nsh frontier-architect/scripts/py.sh tools/diagnose.py ci --fast\n```\n"
        (self.root / "AGENTS.md").write_text(text, encoding="utf-8")
        found = rp.discover_test_command(self.root)
        self.assertEqual(found["command"], [sys.executable, "tools/diagnose.py", "ci", "--fast"])

    def test_none_found_is_unverified(self) -> None:
        found = rp.discover_test_command(self.root)
        self.assertEqual((found["command"], found["status"]), (None, "UNVERIFIED"))

    def test_split_command_preserves_windows_backslashes_and_strips_quotes(self) -> None:
        self.assertEqual(
            rp.split_command(r"C:\hostedtoolcache\Python\3.12\python.exe -m unittest", posix=False),
            [r"C:\hostedtoolcache\Python\3.12\python.exe", "-m", "unittest"],
        )
        self.assertEqual(
            rp.split_command(r'"C:\Program Files\Python312\python.exe" -m unittest', posix=False),
            [r"C:\Program Files\Python312\python.exe", "-m", "unittest"],
        )
        self.assertEqual(
            rp.split_command('"/usr/local/bin/python 3" -m unittest', posix=True),
            ["/usr/local/bin/python 3", "-m", "unittest"],
        )


class TestFailureClassification(unittest.TestCase):
    def test_classify_delta_distinguishes_new_and_same_failures(self) -> None:
        base = {"status": "fail", "failed_tests": ["pkg.T.old"]}
        self.assertEqual(wt.classify_delta(base, {"status": "fail", "failed_tests": ["pkg.T.new"]}), "new failure")
        self.assertEqual(wt.classify_delta(base, {"status": "fail", "failed_tests": ["pkg.T.old", "pkg.T.new"]}), "new failure")
        self.assertEqual(wt.classify_delta(base, {"status": "fail", "failed_tests": ["pkg.T.old"]}), "still failing")
        self.assertEqual(
            wt.classify_delta({"status": "fail", "failed_tests": ["pkg.T.a", "pkg.T.b"]}, {"status": "fail", "failed_tests": ["pkg.T.a"]}),
            "still failing",
        )
        self.assertEqual(wt.classify_delta({"status": "fail"}, {"status": "fail"}), "still failing")
        self.assertEqual(wt.classify_delta({"status": "fail", "failed_tests": []}, {"status": "fail", "failed_tests": []}), "still failing")

    def test_test_findings_disjoint_vs_identical_failures(self) -> None:
        base = {"status": "fail", "failed_tests": ["pkg.T.old"]}
        head_disjoint = {"status": "fail", "failed_tests": ["pkg.T.old", "pkg.T.new"]}
        disjoint = regress_audit._test_findings({"delta": "new failure", "weakened": False, "base": base, "head": head_disjoint}, "abc")[0]
        self.assertEqual((disjoint["kind"], disjoint["severity"]), ("new-failure", "high"))
        self.assertEqual(disjoint["detail"], "new test failure(s) at head: pkg.T.new")

        same = regress_audit._test_findings({"delta": "still failing", "weakened": False, "base": base, "head": base}, "abc")[0]
        self.assertEqual((same["kind"], same["severity"]), ("still-failing", "medium"))
        self.assertEqual(same["detail"], "tests fail at both refs: pkg.T.old")

        from_pass = regress_audit._test_findings(
            {"delta": "new failure", "weakened": False, "base": {"status": "pass", "failed_tests": []}, "head": {"status": "fail", "failed_tests": ["pkg.T.new"]}},
            "abc",
        )[0]
        self.assertEqual(from_pass["detail"], "tests pass at base but fail at head: pkg.T.new")


if __name__ == "__main__":
    unittest.main()
