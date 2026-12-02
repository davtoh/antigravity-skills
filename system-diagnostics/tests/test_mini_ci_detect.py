#!/usr/bin/env python3
"""Unit tests for `system-diagnostics/scripts/mini_ci_detect.py`."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import mini_ci_detect as detect


class TestMiniCiDetectToolsAndStacks(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def _make_fake_venv(self, tools: tuple[str, ...] = ()) -> str:
        scripts = self.root / ".venv" / "Scripts"
        scripts.mkdir(parents=True, exist_ok=True)
        py = scripts / "python.exe"
        py.write_text("", encoding="utf-8")
        for tool in tools:
            (scripts / f"{tool}.exe").write_text("", encoding="utf-8")
        return str(py)

    def test_venv_pytest_and_ruff_without_host_path(self) -> None:
        (self.root / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
        py = self._make_fake_venv(("pytest", "ruff"))
        steps = detect.build_ci_steps(self.root, py)
        self.assertEqual(steps, [[py, "-m", "ruff", "check", "."], [py, "-m", "pytest"]])
        self.assertEqual(detect.build_ci_steps(self.root, py, skip_lint=True), [[py, "-m", "pytest"]])

    def test_venv_without_pytest_falls_back_to_unittest(self) -> None:
        (self.root / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
        py = self._make_fake_venv(())
        steps = detect.build_ci_steps(self.root, py)
        self.assertEqual(steps, [[py, "-m", "unittest", "discover", "-s", ".", "-p", "test_*.py"]])

    def test_pyproject_toml_pytest_and_ruff_linux_token_no_host_leak(self) -> None:
        (self.root / "pyproject.toml").write_text(
            "[tool.pytest.ini_options]\ntestpaths = ['tests']\n\n[tool.ruff]\nline-length = 100\n",
            encoding="utf-8",
        )
        # Even if host which_fn claims nothing or everything, PY_TOKEN relies purely on manifests
        steps = detect.build_ci_steps(self.root, detect.PY_TOKEN, which_fn=lambda _x: None)
        self.assertEqual(steps, [[detect.PY_TOKEN, "-m", "ruff", "check", "."], [detect.PY_TOKEN, "-m", "pytest"]])

    def test_linux_token_does_not_leak_host_ruff_or_pytest(self) -> None:
        (self.root / "tests").mkdir()
        (self.root / "tests" / "test_a.py").write_text("", encoding="utf-8")
        steps = detect.build_ci_steps(self.root, detect.PY_TOKEN, which_fn=lambda x: f"/host/{x}")
        self.assertEqual(steps, [[detect.PY_TOKEN, "-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py"]])

    def test_django_manage_py_check_and_pytest(self) -> None:
        (self.root / "manage.py").write_text("#!/usr/bin/env python\n", encoding="utf-8")
        (self.root / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
        py = self._make_fake_venv(("pytest",))
        steps = detect.build_ci_steps(self.root, py)
        self.assertEqual(steps, [[py, "manage.py", "check"], [py, "-m", "pytest"]])

    def test_non_python_stack_presets(self) -> None:
        cases = (
            ("package.json", "{}\n", "node_repo", [["npm", "test"]]),
            ("go.mod", "module example.com/m\n", "go_repo", [["go", "test", "./..."]]),
            ("Cargo.toml", "[package]\nname = 'demo'\n", "rust_repo", [["cargo", "test"]]),
            ("pubspec.yaml", "name: app\ndependencies:\n  flutter:\n    sdk: flutter\n", "flutter_repo", [["flutter", "test"]]),
            ("pubspec.yaml", "name: cli_pkg\n", "flutter_repo", [["dart", "test"]]),
        )
        for filename, content, expected_layout, expected_steps in cases:
            with tempfile.TemporaryDirectory() as sub:
                sub_root = Path(sub)
                (sub_root / filename).write_text(content, encoding="utf-8")
                self.assertEqual(detect.detect_layout(sub_root), expected_layout)
                self.assertEqual(detect.build_ci_steps(sub_root, "py"), expected_steps)

    def test_workspace_dirs_excluded_and_skills_monorepo_default_pyyaml(self) -> None:
        for name in ("skill-a", "skill-b", "frontier-architect-workspace"):
            tdir = self.root / name / "tests"
            tdir.mkdir(parents=True)
            (tdir / "test_ok.py").write_text("", encoding="utf-8")
        self.assertEqual(detect.discover_skill_test_dirs(self.root), ["skill-a/tests", "skill-b/tests"])
        self.assertEqual(detect.effective_pip_packages(self.root, {}), ["pyyaml"])
        self.assertEqual(detect.effective_pip_packages(self.root, {"pip_packages": []}), [])
        self.assertEqual(detect.effective_pip_packages(self.root, {"pip_packages": ["pytest"]}), ["pytest"])

    def test_recursive_requirements_resolution_and_cycle_safety(self) -> None:
        req_dir = self.root / "requirements"
        req_dir.mkdir()
        (req_dir / "base.txt").write_text("django>=5.0\n-r local.txt\n", encoding="utf-8")
        (req_dir / "local.txt").write_text("-r base.txt # include base\npytest>=8.0\n-r ../../outside.txt\n", encoding="utf-8")
        entries, staged = detect.resolve_requirements_files(self.root, {})
        self.assertEqual(entries, ["requirements/local.txt"])
        self.assertEqual(staged, ["requirements/local.txt", "requirements/base.txt"])

        entries_cfg, staged_cfg = detect.resolve_requirements_files(self.root, {"requirements_files": ["requirements/base.txt"]})
        self.assertEqual(entries_cfg, ["requirements/base.txt"])
        self.assertEqual(staged_cfg, ["requirements/base.txt", "requirements/local.txt"])

    def test_scaffold_config_from_workflow_and_markers(self) -> None:
        wf_dir = self.root / ".github" / "workflows"
        wf_dir.mkdir(parents=True)
        (self.root / "requirements").mkdir()
        (self.root / "requirements" / "local.txt").write_text("pytest\n", encoding="utf-8")
        (self.root / "manage.py").write_text("", encoding="utf-8")
        (self.root / "pyproject.toml").write_text("[tool.pytest.ini_options]\n[tool.ruff]\n", encoding="utf-8")
        (wf_dir / "ci.yml").write_text(
            "jobs:\n  test:\n    steps:\n"
            "      - uses: actions/setup-python@v5\n"
            "        with:\n"
            "          python-version: '3.11'\n"
            "      - run: sudo apt-get install -y --no-install-recommends libgl1 ffmpeg\n"
            "      - run: pip install --upgrade pip setuptools wheel && pip install -r requirements/local.txt -e . ruff\n",
            encoding="utf-8",
        )
        cfg = detect.scaffold_config(self.root)
        self.assertEqual(cfg["docker_image"], "python:3.11-slim")
        self.assertEqual(cfg["apt_packages"], ["libgl1", "ffmpeg"])
        self.assertEqual(cfg["requirements_files"], ["requirements/local.txt"])
        self.assertTrue(cfg["editable_install"])
        self.assertEqual(cfg["pip_packages"], ["ruff"])
        self.assertEqual(cfg["steps"], [
            ["{python}", "-m", "ruff", "check", "."],
            ["{python}", "manage.py", "check"],
            ["{python}", "-m", "pytest"],
        ])


if __name__ == "__main__":
    unittest.main()
