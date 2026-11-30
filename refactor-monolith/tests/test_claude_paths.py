"""Claude Code install layout for refactor-monolith: shims and the tool bridge find the shared engine under .claude/skills."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import auxiliary_tool_bridge as bridge  # noqa: E402

SHIMS = ("css_inspector.py", "surface_scanners.py")


def _run_shim(shim: str, home: Path, work: Path) -> subprocess.CompletedProcess:
    """Import the shim from an isolated folder (no sibling system-diagnostics) with HOME set to `home`."""
    isolated = work / "skills" / "refactor-monolith" / "scripts"
    isolated.mkdir(parents=True)
    (isolated / shim).write_bytes((SCRIPTS / shim).read_bytes())
    env = {k: v for k, v in os.environ.items() if k != "SYSTEM_DIAGNOSTICS_DIR"}
    env.update(HOME=str(home), USERPROFILE=str(home), PYTHONPATH=str(isolated))
    code = f"import {Path(shim).stem} as m; print(getattr(m, 'ENGINE_MARK', 'missing'))"
    return subprocess.run([sys.executable, "-c", code], cwd=work, env=env, capture_output=True, text=True)


def _fake_engine(home: Path, shim: str, folder: str, mark: str) -> None:
    f = home / folder / "skills" / "system-diagnostics" / "scripts" / shim
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(f"ENGINE_MARK = {mark!r}\n", encoding="utf-8")


class TestShimsFindClaudeInstall(unittest.TestCase):
    def test_shims_load_engine_from_claude_install(self):
        for shim in SHIMS:
            with self.subTest(shim=shim), tempfile.TemporaryDirectory() as td:
                home, work = Path(td).resolve() / "home", Path(td).resolve() / "work"
                work.mkdir()
                _fake_engine(home, shim, ".claude", "claude")
                r = _run_shim(shim, home, work)
                self.assertEqual(r.stdout.strip(), "claude", r.stderr)

    def test_claude_install_outranks_legacy_gemini(self):
        for shim in SHIMS:
            with self.subTest(shim=shim), tempfile.TemporaryDirectory() as td:
                home, work = Path(td).resolve() / "home", Path(td).resolve() / "work"
                work.mkdir()
                _fake_engine(home, shim, ".gemini/config", "gemini")
                _fake_engine(home, shim, ".claude", "claude")
                self.assertEqual(_run_shim(shim, home, work).stdout.strip(), "claude")

    def test_legacy_gemini_install_still_works(self):
        for shim in SHIMS:
            with self.subTest(shim=shim), tempfile.TemporaryDirectory() as td:
                home, work = Path(td).resolve() / "home", Path(td).resolve() / "work"
                work.mkdir()
                _fake_engine(home, shim, ".gemini/config", "gemini")
                self.assertEqual(_run_shim(shim, home, work).stdout.strip(), "gemini")

    def test_missing_engine_exits_2_with_a_message(self):
        with tempfile.TemporaryDirectory() as td:
            home, work = Path(td).resolve() / "home", Path(td).resolve() / "work"
            home.mkdir()
            work.mkdir()
            r = _run_shim("css_inspector.py", home, work)
            self.assertEqual(r.returncode, 2)
            self.assertIn("not found in system-diagnostics", r.stderr)


class TestToolBridgeSearchOrder(unittest.TestCase):
    def test_bridge_searches_claude_before_legacy_gemini_for_every_tool(self):
        base = root = Path(tempfile.gettempdir())
        for name in ("diagnose", "cdp_inspect", "docker_audit"):
            paths = [p.replace("\\", "/") for p in bridge._tool_search_paths(name, base, root)]
            claude = [i for i, p in enumerate(paths) if "/.claude/skills/" in p]
            gemini = [i for i, p in enumerate(paths) if "/.gemini/" in p]
            self.assertTrue(claude, f"{name}: no .claude candidate")
            self.assertTrue(gemini, f"{name}: legacy .gemini candidate removed (regression)")
            self.assertLess(min(claude), max(gemini), f"{name}: .claude must be searched before the last legacy path")


if __name__ == "__main__":
    unittest.main()
