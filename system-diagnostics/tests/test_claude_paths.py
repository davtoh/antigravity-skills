"""Claude Code install layout for system-diagnostics: skill-creator lookup and global probes search ~/.claude/skills first."""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import probe_runner  # noqa: E402
import skill_packager  # noqa: E402


def _touch(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("# stub\n", encoding="utf-8")
    return path.resolve()


class TestSkillCreatorLookup(unittest.TestCase):
    def _find(self, home: Path, skills_root: Path):
        with patch.object(Path, "home", return_value=home):
            return skill_packager._find_skill_creator_packager(skills_root)

    def test_finds_user_level_claude_skill_creator(self):
        with tempfile.TemporaryDirectory() as td:
            home, root = Path(td).resolve() / "h", Path(td).resolve() / "repo"
            root.mkdir()
            want = _touch(home / ".claude/skills/skill-creator/scripts/package_skill.py")
            self.assertEqual(self._find(home, root), want)

    def test_finds_synced_layout_used_by_claude_desktop(self):
        with tempfile.TemporaryDirectory() as td:
            home, root = Path(td).resolve() / "h", Path(td).resolve() / "repo"
            root.mkdir()
            want = _touch(home / ".claude/skills/synced/abc_def/skill-creator/scripts/package_skill.py")
            self.assertEqual(self._find(home, root), want)

    def test_repo_copy_wins_then_legacy_gemini_still_found(self):
        with tempfile.TemporaryDirectory() as td:
            home, root = Path(td).resolve() / "h", Path(td).resolve() / "repo"
            legacy = _touch(home / ".gemini/config/skills/skill-creator/scripts/package_skill.py")
            self.assertEqual(self._find(home, root), legacy)
            repo = _touch(root / "skill-creator/scripts/package_skill.py")
            self.assertEqual(self._find(home, root), repo)

    def test_returns_none_when_absent_so_zip_fallback_is_used(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertIsNone(self._find(Path(td).resolve() / "h", Path(td).resolve() / "repo"))


class TestGlobalProbeDirs(unittest.TestCase):
    def _globals(self, home: Path, ws: Path) -> list[Path]:
        with patch.object(Path, "home", return_value=home):
            return [d for d, tag in probe_runner.get_probe_search_dirs(ws) if tag == "global"]

    def test_claude_global_probes_listed_before_legacy_gemini(self):
        with tempfile.TemporaryDirectory() as td:
            home, ws = Path(td).resolve() / "h", Path(td).resolve() / "ws"
            ws.mkdir()
            gem = home / ".gemini/config/skills/system-diagnostics/probes"
            cla = home / ".claude/skills/system-diagnostics/probes"
            gem.mkdir(parents=True)
            cla.mkdir(parents=True)
            self.assertEqual(self._globals(home, ws), [cla, gem])

    def test_no_global_dirs_when_none_installed(self):
        with tempfile.TemporaryDirectory() as td:
            home, ws = Path(td).resolve() / "h", Path(td).resolve() / "ws"
            ws.mkdir()
            home.mkdir()
            self.assertEqual(self._globals(home, ws), [])


_FAKE_PACKAGER = """import sys
from pathlib import Path
from scripts.quick_validate import validate_skill  # only importable when run from the skill-creator root
validate_skill(sys.argv[1])
(Path(sys.argv[2]) / (Path(sys.argv[1]).name + ".skill")).write_text("from-external-packager", encoding="utf-8")
"""


def _fake_creator(root: Path, packager_src: str) -> None:
    (root / "scripts").mkdir(parents=True)
    (root / "scripts" / "__init__.py").write_text("", encoding="utf-8")
    (root / "scripts" / "quick_validate.py").write_text("def validate_skill(p):\n    return True\n", encoding="utf-8")
    (root / "scripts" / "package_skill.py").write_text(packager_src, encoding="utf-8")


class TestExternalPackagerInvocation(unittest.TestCase):
    """Claude's skill-creator imports `scripts.quick_validate`, so it must run from its own root."""

    def _package(self, packager_src: str) -> tuple[Path | None, Path]:
        td = Path(tempfile.mkdtemp()).resolve()
        skill = td / "demo-skill"
        skill.mkdir()
        (skill / "SKILL.md").write_text("---\nname: demo-skill\ndescription: d\n---\n# demo\n", encoding="utf-8")
        _fake_creator(td / "home" / ".claude" / "skills" / "skill-creator", packager_src)
        out = td / "out"
        with patch.object(Path, "home", return_value=td / "home"):
            return skill_packager.package_single_skill(skill, out, skills_root=td / "no-repo-copy"), out

    def test_external_packager_runs_from_its_own_root(self):
        result, _ = self._package(_FAKE_PACKAGER)
        self.assertIsNotNone(result)
        self.assertEqual(result.read_text(encoding="utf-8"), "from-external-packager")

    def test_failing_external_packager_falls_back_to_builtin_zip(self):
        result, out = self._package("import sys\nsys.exit(3)\n")
        self.assertIsNotNone(result, "a broken external packager must not block packaging")
        self.assertTrue(result.is_file() and result.parent == out)
        self.assertNotEqual(result.read_bytes()[:21], b"from-external-packager")


if __name__ == "__main__":
    unittest.main()
