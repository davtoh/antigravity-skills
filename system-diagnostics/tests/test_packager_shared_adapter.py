"""A packaged sibling skill must carry the shared Claude adapter its own adapter points to."""

import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL_DIR / "scripts"))
import skill_packager as sp  # noqa: E402

REPO = SKILL_DIR.parent


class TestSharedAdapterBundling(unittest.TestCase):
    def _stage(self, name: str) -> Path:
        tmp = Path(tempfile.mkdtemp()).resolve()
        return sp.stage_standalone_skill(REPO / name, tmp)

    def test_sibling_skills_get_the_shared_adapter(self):
        shared = (SKILL_DIR / "references" / "claude-adapter.md").read_text(encoding="utf-8")
        for name in ("frontier-architect", "refactor-monolith", "app-debugger"):
            staged = self._stage(name)
            bundled = staged / "references" / sp.SHARED_ADAPTER_NAME
            self.assertTrue(bundled.is_file(), name)
            self.assertEqual(bundled.read_text(encoding="utf-8"), shared)

    def test_system_diagnostics_does_not_duplicate_itself(self):
        staged = self._stage("system-diagnostics")
        self.assertFalse((staged / "references" / sp.SHARED_ADAPTER_NAME).exists())

    def test_pointer_in_each_sibling_adapter_names_the_bundled_file(self):
        for name in ("frontier-architect", "refactor-monolith"):
            text = (REPO / name / "references" / "claude-adapter.md").read_text(encoding="utf-8")
            self.assertIn(sp.SHARED_ADAPTER_NAME, text, name)


if __name__ == "__main__":
    unittest.main()
