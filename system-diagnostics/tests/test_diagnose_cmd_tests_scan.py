#!/usr/bin/env python3
"""diagnose.py `tests` and `scan` subcommand execution tests (split from test_diagnose.py)."""

import argparse
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = SKILL_DIR / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import diagnose


class TestCmdTests(unittest.TestCase):
    """cmd_tests discovery, positional conversion and repo-root resolution."""

    def test_cmd_tests_executes_test_runner(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            with patch("diagnose.run_native") as mock_run:
                mock_run.return_value = 0
                args = argparse.Namespace(path=tmpdir, args=["discover"])
                code = diagnose.cmd_tests(args)
                self.assertEqual(code, 0)
                mock_run.assert_called_once()
                called_cmd = mock_run.call_args[0][0]
                self.assertIn("-m", called_cmd)
                self.assertIn("unittest", called_cmd)

    def test_cmd_tests_auto_discovers_tests_subdir_or_dot(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            tests_dir = root / "tests"
            tests_dir.mkdir()
            with patch("diagnose.run_native") as mock_run:
                mock_run.return_value = 0
                self.assertEqual(diagnose.cmd_tests(argparse.Namespace(path=str(root), args=[])), 0)
                cmd_root = mock_run.call_args[0][0]
                self.assertEqual(cmd_root[-4:], ["-s", "tests", "-p", "test_*.py"])

                self.assertEqual(diagnose.cmd_tests(argparse.Namespace(path=str(tests_dir), args=[])), 0)
                cmd_sub = mock_run.call_args[0][0]
                self.assertEqual(cmd_sub[-4:], ["-s", ".", "-p", "test_*.py"])

    def test_cmd_tests_converts_positional_dir_and_file_to_discover(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir).resolve()
            sub_tests = root / "skills" / "demo" / "tests"
            sub_tests.mkdir(parents=True)
            test_file = sub_tests / "test_sample.py"
            test_file.write_text("import unittest\n", encoding="utf-8")
            with patch("diagnose.run_native") as mock_run:
                mock_run.return_value = 0
                rc_dir = diagnose.cmd_tests(argparse.Namespace(path=str(root), args=["skills/demo/tests"]))
                self.assertEqual(rc_dir, 0)
                cmd_dir = mock_run.call_args[0][0]
                self.assertEqual(cmd_dir[-4:], ["-s", str(sub_tests), "-p", "test_*.py"])

                rc_file = diagnose.cmd_tests(argparse.Namespace(path=str(root), args=["skills/demo/tests/test_sample.py"]))
                self.assertEqual(rc_file, 0)
                cmd_file = mock_run.call_args[0][0]
                self.assertEqual(cmd_file[-4:], ["-s", str(sub_tests), "-p", "test_sample.py"])

    def test_cmd_tests_resolves_parent_repo_root_when_path_is_tests_dir(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / ".git").mkdir()
            (root / "pkg").mkdir()
            (root / "pkg" / "__init__.py").write_text("VAL = 42\n", encoding="utf-8")
            (root / "tests").mkdir()
            (root / "tests" / "test_ok.py").write_text(
                "import unittest\nfrom pkg import VAL\nclass T(unittest.TestCase):\n    def test_v(self): self.assertEqual(VAL, 42)\n",
                encoding="utf-8",
            )
            rc = diagnose.cmd_tests(argparse.Namespace(path=str(root / "tests"), args=[], timeout=30.0))
            self.assertEqual(rc, 0)

    def test_cmd_tests_adds_parent_dir_to_pythonpath_for_multiple_files(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir).resolve()
            tdir = root / "pkg" / "tests"
            tdir.mkdir(parents=True)
            (tdir / "_helper.py").write_text("VALUE = 7\n", encoding="utf-8")
            (tdir / "test_a.py").write_text(
                "import unittest\nfrom _helper import VALUE\nclass A(unittest.TestCase):\n    def test_a(self): self.assertEqual(VALUE, 7)\n",
                encoding="utf-8",
            )
            (tdir / "test_b.py").write_text(
                "import unittest\nclass B(unittest.TestCase):\n    def test_b(self): self.assertTrue(True)\n",
                encoding="utf-8",
            )
            rc = diagnose.cmd_tests(argparse.Namespace(path=str(root), args=["pkg/tests/test_a.py", "pkg/tests/test_b.py"], timeout=30.0))
            self.assertEqual(rc, 0)


class TestCmdScan(unittest.TestCase):
    """cmd_scan / cmd_scaffold_defect execution and catalog persistence."""

    def test_cmd_scan_and_scaffold_execution(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            code_file = root / "service.py"
            code_file.write_text("def process(items=[]):\n    pass\n", encoding="utf-8")

            # 1. Test cmd_scan
            args_scan = argparse.Namespace(path=str(root), deep=False, json=True, strict=False)
            code = diagnose.cmd_scan(args_scan)
            self.assertEqual(code, 0)
            cat_file = root / ".diagnostics" / "defect_catalog.json"
            self.assertTrue(cat_file.is_file())

            # 2. Test cmd_scaffold_defect
            args_scaf = argparse.Namespace(
                path=str(root), id="DEFECT-001", branch=False, elevate=False, fix=True, json=True
            )
            code_scaf = diagnose.cmd_scaffold_defect(args_scaf)
            self.assertEqual(code_scaf, 0)
            self.assertTrue((root / "tests" / "quarantine" / "test_defect_001.py").is_file())

    def test_cmd_scan_multiple_paths(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "pkg_a").mkdir()
            (root / "pkg_b").mkdir()
            (root / "pkg_a" / "a.py").write_text("def f(x=[]):\n    pass\n", encoding="utf-8")
            (root / "pkg_b" / "b.js").write_text("eval('1');\n", encoding="utf-8")
            old_cwd = os.getcwd()
            try:
                os.chdir(root)
                args_scan = argparse.Namespace(path=["pkg_a", "pkg_b"], deep=False, json=True, strict=False)
                code = diagnose.cmd_scan(args_scan)
            finally:
                os.chdir(old_cwd)
            self.assertEqual(code, 0)
            cat_file = root / ".diagnostics" / "defect_catalog.json"
            self.assertTrue(cat_file.is_file())
            self.assertIn("DEFECT-002", cat_file.read_text(encoding="utf-8"))

    def test_scan_and_save_single_file_uses_parent_workspace(self):
        import shadow_prober
        with tempfile.TemporaryDirectory() as tmpdir:
            sub = Path(tmpdir) / "nested"
            sub.mkdir()
            f = sub / "a.py"
            f.write_text("def f(x=[]):\n    pass\n", encoding="utf-8")
            _, json_path, _ = shadow_prober.scan_and_save(f)
            self.assertEqual(json_path.parent.parent.resolve(), sub.resolve())


if __name__ == "__main__":
    unittest.main()
