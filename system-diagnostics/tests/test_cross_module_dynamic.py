#!/usr/bin/env python3
"""Cross-module missing-attribute scan: tuple self-assignments and unscanned bases."""

import ast
import sys
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from cross_module_rules import scan_cross_module_defects


def _missing(*sources: str) -> list[str]:
    parsed = [(f"m{i}.py", ast.parse(s)) for i, s in enumerate(sources)]
    return [d["rule_id"] for d in scan_cross_module_defects(parsed) if d["rule_id"] == "CROSS_MODULE_MISSING_ATTR"]


CALLER = "def run(w: Widget):\n    return w.{attr}\n"


class TestDynamicClassSuppression(unittest.TestCase):
    def test_tuple_assignment_to_self_counts_as_declared(self):
        cls = (
            "class Widget:\n"
            "    def __init__(self):\n"
            "        self.a, (self.b, *self.c) = 1, (2, 3)\n"
            "        [self.d, self.e] = 4, 5\n"
        )
        for attr in "abcde":
            self.assertEqual(_missing(cls, CALLER.format(attr=attr)), [], attr)

    def test_base_outside_scanned_files_is_dynamic(self):
        cls = "class Widget(ThirdPartyBase):\n    def go(self): pass\n"
        self.assertEqual(_missing(cls, CALLER.format(attr="anything")), [])

    def test_real_missing_attribute_still_reported(self):
        cls = "class Widget:\n    def __init__(self):\n        self.a, self.b = 1, 2\n"
        self.assertEqual(_missing(cls, CALLER.format(attr="nope")), ["CROSS_MODULE_MISSING_ATTR"])

    def test_scanned_base_chain_still_reported(self):
        cls = "class Base:\n    pass\nclass Widget(Base):\n    def go(self): pass\n"
        self.assertEqual(_missing(cls, CALLER.format(attr="nope")), ["CROSS_MODULE_MISSING_ATTR"])


if __name__ == "__main__":
    unittest.main()
