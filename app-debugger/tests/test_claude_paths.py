"""Claude Code install layout: run_diagnose.py finds diagnose.py under ~/.claude/skills and keeps legacy Gemini paths."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import run_diagnose  # noqa: E402


def _fake_engine(home: Path, parts: tuple[str, ...]) -> Path:
    target = home.joinpath(*parts, "system-diagnostics", "scripts", "diagnose.py")
    target.parent.mkdir(parents=True)
    target.write_text("# fake\n", encoding="utf-8")
    return target.resolve()


class TestClaudeInstallLayout(unittest.TestCase):
    def _resolve(self, home: Path, cwd: Path) -> Path | None:
        # Isolate from the real sibling skill folder and env overrides.
        env = {k: v for k, v in os.environ.items() if k not in ("DIAGNOSE_CLI_PATH", "SYSTEM_DIAGNOSTICS_DIR")}
        with patch.dict(os.environ, env, clear=True), patch.object(Path, "home", return_value=home):
            cands = [c for c in run_diagnose._get_candidate_paths(cwd) if str(c).startswith((str(home), str(cwd)))]
            return next((c.resolve() for c in cands if c.is_file()), None)

    def test_user_level_claude_install_is_found(self):
        with tempfile.TemporaryDirectory() as td:
            home, cwd = Path(td).resolve() / "home", Path(td).resolve() / "proj"
            cwd.mkdir()
            want = _fake_engine(home, (".claude", "skills"))
            self.assertEqual(self._resolve(home, cwd), want)

    def test_project_level_claude_install_is_found(self):
        with tempfile.TemporaryDirectory() as td:
            home, cwd = Path(td).resolve() / "home", Path(td).resolve() / "proj"
            home.mkdir()
            want = _fake_engine(cwd, (".claude", "skills"))
            self.assertEqual(self._resolve(home, cwd), want)

    def test_legacy_gemini_install_still_found(self):
        with tempfile.TemporaryDirectory() as td:
            home, cwd = Path(td).resolve() / "home", Path(td).resolve() / "proj"
            cwd.mkdir()
            want = _fake_engine(home, (".gemini", "config", "skills"))
            self.assertEqual(self._resolve(home, cwd), want)

    def test_claude_location_outranks_legacy_gemini(self):
        with tempfile.TemporaryDirectory() as td:
            home, cwd = Path(td).resolve() / "home", Path(td).resolve() / "proj"
            cwd.mkdir()
            _fake_engine(home, (".gemini", "config", "skills"))
            want = _fake_engine(home, (".claude", "skills"))
            self.assertEqual(self._resolve(home, cwd), want)


if __name__ == "__main__":
    unittest.main()
