"""Direct tests for scripts/audit_models.py dataclasses and thresholds."""

import dataclasses
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.audit_models import AuditThresholds, ClassMetric, FileReport, FunctionMetric


class AuditModelsTests(unittest.TestCase):
    def test_threshold_defaults_match_budgets(self):
        t = AuditThresholds()
        self.assertEqual((t.warn_file_lines, t.max_file_lines), (350, 500))
        self.assertEqual((t.warn_class_methods, t.max_class_methods), (10, 12))
        self.assertEqual(t.max_func_lines, 40)

    def test_thresholds_are_frozen(self):
        with self.assertRaises(dataclasses.FrozenInstanceError):
            AuditThresholds().max_file_lines = 1  # type: ignore[misc]

    def test_file_report_defaults_and_independent_lists(self):
        a, b = FileReport("a.py", 10, "ok"), FileReport("b.py", 20, "ok")
        self.assertEqual((a.parser_mode, a.sloc), ("ast", 0))
        a.classes.append(ClassMetric("C", 1, 5, 5, 0, "ok"))
        self.assertEqual(b.classes, [])
        self.assertEqual(a.classes[0].methods, [])

    def test_function_metric_fields(self):
        f = FunctionMetric("f", "C.f", 3, 9, 7, "warn")
        self.assertEqual((f.qualname, f.lines, f.status), ("C.f", 7, "warn"))


if __name__ == "__main__":
    unittest.main()
