#!/usr/bin/env python3
"""``audit`` and ``regress-audit`` must measure a function the same way (PR #16 failed in CI on functions ``audit`` had passed)."""

import ast
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import regress_checks  # noqa: E402
import static_auditor  # noqa: E402
from function_length import code_lines  # noqa: E402


def function(code: int, padding: int = 0) -> str:
    """Source of ``f`` with ``code`` code lines, plus ``padding`` comment lines and as many blank lines."""
    return "def f():\n" + "    # why\n\n" * padding + "    x = 1\n" * (code - 1)


class TestFunctionLength(unittest.TestCase):
    def audit_messages(self, src: str, limit: int) -> list[str]:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp).resolve() / "m.py"
            path.write_text(src, encoding="utf-8")
            return [i["message"] for i in static_auditor.audit_modularity_budgets(path, max_fn_lines=limit)]

    def test_both_tools_give_the_same_length(self) -> None:
        src = function(12, padding=20)
        self.assertEqual(regress_checks._fn_lengths(src), {"f": 12})
        self.assertEqual(self.audit_messages(src, 11), ["Function 'f' is 12 lines (budget <= 11)."])

    def test_limit_is_40_code_lines_in_both_tools(self) -> None:
        for code, over in ((40, False), (41, True)):
            with self.subTest(code=code):
                src = function(code, padding=3)
                self.assertEqual(regress_checks._fn_lengths(src)["f"] > regress_checks.FN_MAX, over)
                self.assertEqual(bool(self.audit_messages(src, 40)), over)

    def test_trailing_comments_count_and_crlf_does_not_matter(self) -> None:
        src = "async def f():\r\n    x = 1  # kept\r\n\r\n    # skipped\r\n    return x\r\n"
        node = ast.parse(src).body[0]
        assert isinstance(node, ast.AsyncFunctionDef)
        self.assertEqual(code_lines(src, node), 3)


if __name__ == "__main__":
    unittest.main()
