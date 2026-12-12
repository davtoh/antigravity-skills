"""Direct tests for scaffold_templates.py."""
import sys
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import scaffold_templates as st


class ScaffoldTemplatesTests(unittest.TestCase):
    def test_catalog_markdown_splits_active_and_closed(self):
        cat = {
            "workspace": "/w", "updated_at": "T", "summary": {"total": 2, "by_severity": {"HIGH": 1}},
            "defects": [
                {"id": "DEFECT-001", "fingerprint": "DEF-X-1", "severity": "HIGH", "symbol": "f", "file": "a.py", "line": 3,
                 "rule_id": "R1", "status": "quarantined"},
                {"id": "DEFECT-002", "fingerprint": "DEF-X-2", "file": "b.py", "line": 1, "rule_id": "R2",
                 "status": "resolved", "resolution": "a|b"},
            ],
        }
        md = st.generate_catalog_markdown(cat)
        self.assertTrue(md.endswith("\n"))
        self.assertIn("| DEFECT-001 | `DEF-X-1` | HIGH | tactical | `f` | `a.py:3` | R1 | quarantined |", md)
        self.assertIn("## Resolved & Dismissed History", md)
        self.assertIn("a\\|b", md)
        self.assertIn("- **HIGH:** 1", md)

    def test_catalog_without_closed_has_no_history(self):
        md = st.generate_catalog_markdown({"defects": []})
        self.assertNotIn("Resolved & Dismissed History", md)
        self.assertIn("## Remediation Workflows", md)

    def test_tactical_test_code_compiles(self):
        code = st.build_tactical_test_code("DEFECT-007", "SOME_RULE", "pkg/mod.py", "Cls.meth", "msg", "fix it")
        compile(code, "<tactical>", "exec")
        self.assertIn("class TestDefect007", code)
        self.assertIn("pkg/mod.py", code)

    def test_architectural_brief(self):
        b = st.generate_architectural_brief({"id": "DEFECT-9", "rule_id": "R", "file": "f.py", "line": 2, "message": "boom"})
        self.assertIn("DEFECT-9 (R)", b)
        self.assertIn("f.py:2", b)
        self.assertIn("boom", b)
        self.assertIn("Target Symbol:  -", b)


if __name__ == "__main__":
    unittest.main()
