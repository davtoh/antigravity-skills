"""Cross-platform launcher tests for scripts/py.sh (POSIX) and scripts/py.cmd (Windows)."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import venv
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
SH_LAUNCHER = SCRIPTS_DIR / "py.sh"
CMD_LAUNCHER = SCRIPTS_DIR / "py.cmd"
SH_BIN = shutil.which("sh")
REPO_ROOT = SCRIPTS_DIR.parents[1]
SKILLS = ("frontier-architect", "system-diagnostics", "app-debugger", "refactor-monolith")


class LauncherPackagingInvariantsTests(unittest.TestCase):
    def test_both_launchers_exist_and_py_sh_uses_lf_only(self):
        self.assertTrue(SH_LAUNCHER.is_file())
        self.assertTrue(CMD_LAUNCHER.is_file())
        raw_sh = SH_LAUNCHER.read_bytes()
        self.assertNotIn(b"\r\n", raw_sh, "py.sh must keep LF line endings even on Windows checkouts")
        self.assertTrue(raw_sh.startswith(b"#!/bin/sh\n"))

    def test_py_cmd_checks_cwd_venv_before_virtual_env(self):
        text = CMD_LAUNCHER.read_text(encoding="utf-8")
        self.assertIn(r"%CD%\.venv\Scripts\python.exe", text)
        self.assertLess(text.index("%CWD_VENV%"), text.index("%VIRTUAL_ENV%"))

    def test_py_sh_checks_windows_scripts_python_exe_after_bin_python(self):
        text = SH_LAUNCHER.read_text(encoding="utf-8")
        tokens = (
            '"$PWD/.venv/bin/python"',
            '"$PWD/.venv/Scripts/python.exe"',
            '"$VIRTUAL_ENV/bin/python"',
            '"$VIRTUAL_ENV/Scripts/python.exe"',
        )
        positions = [text.index(tok) for tok in tokens]
        self.assertEqual(positions, sorted(positions), f"Unexpected venv lookup order in py.sh: {dict(zip(tokens, positions))}")

    def test_all_four_skills_ship_the_same_launchers(self):
        for launcher in (SH_LAUNCHER, CMD_LAUNCHER):
            expected = launcher.read_bytes()
            for skill in SKILLS:
                with self.subTest(skill=skill, launcher=launcher.name):
                    copy = REPO_ROOT / skill / "scripts" / launcher.name
                    self.assertTrue(copy.read_bytes() == expected, f"{skill}/scripts/{launcher.name} differs")


@unittest.skipIf(os.name == "nt", "POSIX .venv/bin layout")
class PyShVenvOrderTests(unittest.TestCase):
    """Every skill's py.sh tries ./.venv, then $VIRTUAL_ENV; stub interpreters print which one ran."""

    def _run_order(self, skill: str, cwd_venv_ok: bool, cwd_rel: str = "bin/python", env_rel: str = "bin/python", include_cwd: bool = True) -> str:
        with tempfile.TemporaryDirectory() as tmp:
            ws, other = Path(tmp).resolve() / "ws", Path(tmp).resolve() / "other venv"
            ws.mkdir(parents=True, exist_ok=True)
            entries = ([(ws / ".venv", "cwd", 0 if cwd_venv_ok else 1, cwd_rel)] if include_cwd else []) + [(other, "env", 0, env_rel)]
            for venv_dir, label, check_exit, rel in entries:
                stub = venv_dir / rel
                stub.parent.mkdir(parents=True, exist_ok=True)
                stub.write_text(f'#!/bin/sh\n[ "$1" = "-c" ] && exit {check_exit}\necho {label}\n', encoding="utf-8")
                stub.chmod(0o755)
            out = subprocess.run(
                ["/bin/sh", str(REPO_ROOT / skill / "scripts" / "py.sh"), "x.py"], cwd=ws,
                capture_output=True, text=True, timeout=30,
                env={"PATH": "/nonexistent", "PY_SH_FALLBACKS": "", "VIRTUAL_ENV": str(other)},
            )
        self.assertEqual(out.returncode, 0, out.stderr)
        return out.stdout.strip()

    def test_prefers_cwd_venv_over_virtual_env(self):
        for skill in SKILLS:
            with self.subTest(skill=skill):
                self.assertEqual(self._run_order(skill, cwd_venv_ok=True), "cwd")

    def test_too_old_cwd_venv_falls_back_to_virtual_env(self):
        for skill in SKILLS:
            with self.subTest(skill=skill):
                self.assertEqual(self._run_order(skill, cwd_venv_ok=False), "env")

    def test_resolves_windows_scripts_python_exe_when_bin_absent(self):
        for skill in SKILLS:
            with self.subTest(skill=skill, case="cwd"):
                self.assertEqual(self._run_order(skill, cwd_venv_ok=True, cwd_rel="Scripts/python.exe", env_rel="bin/python"), "cwd")
            with self.subTest(skill=skill, case="env"):
                self.assertEqual(self._run_order(skill, cwd_venv_ok=True, env_rel="Scripts/python.exe", include_cwd=False), "env")


@unittest.skipIf(os.name == "nt" and not SH_BIN, "sh not available on this Windows host")
class PyShLauncherTests(unittest.TestCase):
    def setUp(self):
        self._sh = SH_BIN or "/bin/sh"

    def test_runs_script_with_args_and_propagates_exit_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            script = root / "echo.py"
            script.write_text(
                "import sys; print(sys.version_info[0], *sys.argv[1:]); sys.exit(int(sys.argv[1]))\n",
                encoding="utf-8",
            )
            ok = subprocess.run([self._sh, str(SH_LAUNCHER), str(script), "0", "a b"], capture_output=True, text=True, timeout=30)
            bad = subprocess.run([self._sh, str(SH_LAUNCHER), str(script), "2"], capture_output=True, text=True, timeout=30)
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertEqual(ok.stdout.strip(), "3 0 a b")
        self.assertEqual(bad.returncode, 2)

    @unittest.skipIf(os.name == "nt", "POSIX empty-PATH isolation uses /bin/sh directly")
    def test_fails_cleanly_without_python(self):
        with tempfile.TemporaryDirectory() as tmp:  # not the repo root: a .venv there would be used first
            out = subprocess.run(
                ["/bin/sh", str(SH_LAUNCHER), "x.py"], cwd=tmp,
                capture_output=True, text=True, env={"PATH": "/nonexistent", "PY_SH_FALLBACKS": ""}, timeout=30,
            )
        self.assertEqual(out.returncode, 127)
        self.assertIn("no Python 3.10+", out.stderr)

    @unittest.skipIf(os.name == "nt", "POSIX empty-PATH isolation uses /bin/sh directly")
    def test_uses_a_fallback_python_that_is_not_on_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp).resolve() / "ok.py"
            script.write_text("print('ran')\n", encoding="utf-8")
            out = subprocess.run(
                ["/bin/sh", str(SH_LAUNCHER), str(script)], cwd=tmp,
                capture_output=True, text=True,
                env={"PATH": "/nonexistent", "PY_SH_FALLBACKS": sys.executable}, timeout=30,
            )
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.strip(), "ran")


    @unittest.skipUnless(os.name == "nt" and SH_BIN, "Windows .venv/Scripts layout via sh")
    def test_windows_sh_resolves_scripts_python_exe(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            ws = root / "ws"
            ws.mkdir()
            env_venv = root / "env_venv"
            venv.EnvBuilder(with_pip=False).create(env_venv)
            script = ws / "which_py.py"
            script.write_text("import sys; print(sys.executable)\n", encoding="utf-8")
            env = {k: v for k, v in os.environ.items() if k.upper() != "VIRTUAL_ENV"}
            env["VIRTUAL_ENV"] = str(env_venv)
            out_env = subprocess.run([self._sh, str(SH_LAUNCHER), str(script)], cwd=ws, capture_output=True, text=True, env=env, timeout=30)
            self.assertEqual(out_env.returncode, 0, out_env.stderr)
            self.assertEqual(Path(out_env.stdout.strip()).resolve(), (env_venv / "Scripts" / "python.exe").resolve())
            cwd_venv = ws / ".venv"
            venv.EnvBuilder(with_pip=False).create(cwd_venv)
            out_cwd = subprocess.run([self._sh, str(SH_LAUNCHER), str(script)], cwd=ws, capture_output=True, text=True, env=env, timeout=30)
            self.assertEqual(out_cwd.returncode, 0, out_cwd.stderr)
            self.assertEqual(Path(out_cwd.stdout.strip()).resolve(), (cwd_venv / "Scripts" / "python.exe").resolve())


@unittest.skipUnless(os.name == "nt", "py.cmd requires Windows cmd.exe")
class PyCmdLauncherTests(unittest.TestCase):
    def _clean_env(self, **overrides: str) -> dict[str, str]:
        env = {k: v for k, v in os.environ.items() if k.upper() != "VIRTUAL_ENV"}
        env.update(overrides)
        return env

    def test_runs_script_and_preserves_parentheses_and_spaces(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp).resolve() / "echo.py"
            script.write_text("import json, sys; print(json.dumps(sys.argv[1:]))\n", encoding="utf-8")
            out = subprocess.run(
                ["cmd", "/c", str(CMD_LAUNCHER), str(script), "pytest (45 passed)", "two words"],
                capture_output=True, text=True, env=self._clean_env(), timeout=30,
            )
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.strip(), '["pytest (45 passed)", "two words"]')

    def test_propagates_nonzero_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp).resolve() / "exit_code.py"
            script.write_text("import sys; sys.exit(int(sys.argv[1]))\n", encoding="utf-8")
            for expected in (1, 2, 124):
                out = subprocess.run(
                    ["cmd", "/c", str(CMD_LAUNCHER), str(script), str(expected)],
                    capture_output=True, text=True, env=self._clean_env(), timeout=30,
                )
                self.assertEqual(out.returncode, expected, f"Expected exit {expected}, got {out.returncode}")

    def test_fails_cleanly_with_127_when_no_python_on_path(self):
        with tempfile.TemporaryDirectory() as empty_dir:
            sys_root = os.environ.get("SystemRoot", r"C:\Windows")
            comspec = os.environ.get("COMSPEC", rf"{sys_root}\System32\cmd.exe")
            env = {"PATH": str(Path(empty_dir).resolve()), "SystemRoot": sys_root, "COMSPEC": comspec}
            out = subprocess.run([comspec, "/c", str(CMD_LAUNCHER), "x.py"], capture_output=True, text=True, env=env, timeout=30)
        self.assertEqual(out.returncode, 127)
        self.assertIn("no Python 3.10+", out.stderr)

    def test_skips_old_python_shim_and_falls_back_to_valid_interpreter(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            fake_bin = root / "fake_bins"
            fake_bin.mkdir()
            # Isolated PATH with no py.exe: fake python.cmd exits 1 (< 3.10), valid python3.cmd delegates to sys.executable.
            (fake_bin / "python.cmd").write_text("@echo off\r\nexit /b 1\r\n", encoding="utf-8")
            (fake_bin / "python3.cmd").write_text(f'@echo off\r\n"{sys.executable}" %*\r\n', encoding="utf-8")
            script = root / "ok.py"
            script.write_text("import sys; print(sys.version_info[0])\n", encoding="utf-8")
            sys_root = os.environ.get("SystemRoot", r"C:\Windows")
            comspec = os.environ.get("COMSPEC", rf"{sys_root}\System32\cmd.exe")
            env = {"PATH": str(fake_bin), "SystemRoot": sys_root, "COMSPEC": comspec}
            out = subprocess.run([comspec, "/c", str(CMD_LAUNCHER), str(script)], capture_output=True, text=True, env=env, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.strip(), "3")

    def test_no_self_recursion_when_cwd_is_scripts_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp).resolve() / "ok.py"
            script.write_text("print('cwd-ok')\n", encoding="utf-8")
            out = subprocess.run(
                ["cmd", "/c", "py.cmd", str(script)],
                cwd=SCRIPTS_DIR, capture_output=True, text=True, env=self._clean_env(), timeout=15,
            )
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.strip(), "cwd-ok")

    def test_prefers_cwd_venv_over_virtual_env(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            ws = root / "ws"
            ws.mkdir()
            cwd_venv = ws / ".venv"
            env_venv = root / "other_venv"
            venv.EnvBuilder(with_pip=False).create(cwd_venv)
            venv.EnvBuilder(with_pip=False).create(env_venv)
            script = ws / "which_py.py"
            script.write_text("import sys; print(sys.executable)\n", encoding="utf-8")
            out = subprocess.run(
                ["cmd", "/c", str(CMD_LAUNCHER), str(script)],
                cwd=ws, capture_output=True, text=True,
                env=self._clean_env(VIRTUAL_ENV=str(env_venv)), timeout=30,
            )
        self.assertEqual(out.returncode, 0, out.stderr)
        resolved = Path(out.stdout.strip()).resolve()
        self.assertEqual(resolved, (cwd_venv / "Scripts" / "python.exe").resolve())


if __name__ == "__main__":
    unittest.main()
