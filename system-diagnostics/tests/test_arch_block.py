"""Tests for arch_block: generated ARCHITECTURE.md block, staleness check, ci wiring."""

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import arch_block  # noqa: E402
import mini_ci_detect  # noqa: E402


class ArchBlockTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve()
        shutil.copytree(SCRIPTS, self.root / "system-diagnostics" / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
        (self.root / "ARCHITECTURE.md").write_text(f"# A\n{arch_block.BEGIN}\n{arch_block.END}\n", encoding="utf-8")

    def _run(self, mode: str) -> int:
        return arch_block.main(["--root", str(self.root), mode])

    def test_write_then_check_passes(self) -> None:
        self.assertEqual(self._run("--write"), 0)
        self.assertEqual(self._run("--check"), 0)

    def test_hand_edit_makes_check_fail(self) -> None:
        self._run("--write")
        doc = self.root / "ARCHITECTURE.md"
        doc.write_text(doc.read_text(encoding="utf-8").replace("| `app-debugger` |", "| `app-debugger` x |"), encoding="utf-8")
        self.assertEqual(self._run("--check"), 1)

    def test_missing_markers_is_error(self) -> None:
        (self.root / "ARCHITECTURE.md").write_text("# A\n", encoding="utf-8")
        self.assertEqual(self._run("--check"), 2)

    def test_ci_step_only_with_markers(self) -> None:
        steps = mini_ci_detect._arch_block_step(self.root, "py")
        self.assertEqual(steps[0][1], "system-diagnostics/scripts/arch_block.py")
        self.assertIn("--check", steps[0])
        (self.root / "ARCHITECTURE.md").write_text("# A\n", encoding="utf-8")
        self.assertEqual(mini_ci_detect._arch_block_step(self.root, "py"), [])


if __name__ == "__main__":
    unittest.main()
