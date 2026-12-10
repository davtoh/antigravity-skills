"""Direct tests for changelog_archive.py."""
import tempfile
import sys
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import changelog_archive as ca


class ChangelogArchiveTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp()).resolve()

    def test_resolve_creates_gitignored_default(self):
        d = ca.resolve_archive_dir(self.root)
        self.assertEqual(d, self.root / ".changelogs")
        self.assertEqual((d / ".gitignore").read_text(encoding="utf-8"), "*\n")

    def test_resolve_prefers_existing_and_custom(self):
        (self.root / "docs" / "my-changelog").mkdir(parents=True)
        self.assertEqual(ca.resolve_archive_dir(self.root), self.root / "docs" / "my-changelog")
        custom = ca.resolve_archive_dir(self.root, "out/arch")
        self.assertEqual(custom, self.root / "out" / "arch")
        self.assertTrue(custom.is_dir())

    def test_parse_changelog_prologue_and_entries(self):
        prologue, entries = ca.parse_changelog("# T\n\nintro\n## A 2024-03-01\n- x\n## B 2023-09-10\n- y\n")
        self.assertIn("intro", prologue)
        self.assertEqual([e.header for e in entries], ["## A 2024-03-01", "## B 2023-09-10"])
        self.assertEqual((entries[0].year, entries[0].half, entries[1].half), (2024, "H1", "H2"))

    def test_parse_empty_uses_default_prologue(self):
        self.assertEqual(ca.parse_changelog("")[0], "# Changelog\n\n")

    def test_compact_short_unchanged_long_trimmed(self):
        short = ca.ChangelogEntry("## s", ["- a"])
        self.assertEqual(short.compact(), "## s\n- a\n")
        body = ["- **Type**: feat", "- **Files**:"] + [f"  - f{i}" for i in range(12)] + [f"noise {i}" for i in range(20)]
        out = ca.ChangelogEntry("## big 2024-01-01", body).compact()
        self.assertIn("(+more modified files)", out)
        self.assertLess(len(out.splitlines()), len(body))

    def test_rotate_archives_overflow_and_dedups(self):
        arch = self.root / "arch"
        arch.mkdir()
        entries = [ca.ChangelogEntry(f"## E{i} 2022-02-0{i}", ["- l"] * 5) for i in range(1, 6)]
        entries.append(ca.ChangelogEntry("## E1 2022-02-01", ["- dup"]))
        text, shards = ca.rotate_entries("# C\n\n", entries, arch, max_lines=10, min_entries=3)
        for h in ("E1", "E2", "E3"):
            self.assertIn(h, text)
        self.assertNotIn("E5", text)
        self.assertEqual([s.name for s in shards], ["changelog_2022_H1.md"])
        shard = shards[0].read_text(encoding="utf-8")
        self.assertTrue(shard.startswith(ca.AI_GUARD_BANNER))
        self.assertIn("E5", shard)

    def test_rotate_no_entries(self):
        self.assertEqual(ca.rotate_entries("p", [], self.root), ("p", []))


if __name__ == "__main__":
    unittest.main()
