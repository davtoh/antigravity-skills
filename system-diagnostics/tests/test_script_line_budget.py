"""Guard: no skill script may reach the 350-line budget without a recorded exception (AGENTS.md Rule 1)."""

import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
BUDGET = 350  # audit flags files with lines >= BUDGET
# Recorded exceptions: repo-relative POSIX path -> reason. Keep empty unless justified.
EXCEPTIONS: dict[str, str] = {}
SKIP_PARTS = {"tests", "evals", ".venv", "node_modules", ".diagnostics", "__pycache__"}
SKIP_ROOT_PREFIXES = ("frontier-architect-workspace/",)


def _scripts():
    for skill in sorted(p for p in REPO.iterdir() if p.is_dir() and (p / "scripts").is_dir()):
        for f in sorted((skill / "scripts").rglob("*.py")):
            rel = f.relative_to(REPO).as_posix()
            if SKIP_PARTS & set(f.relative_to(REPO).parts) or rel.startswith(SKIP_ROOT_PREFIXES):
                continue
            yield rel, f


class TestScriptLineBudget(unittest.TestCase):
    def test_no_script_at_or_over_budget_without_exception(self):
        over = {rel: n for rel, f in _scripts() if (n := len(f.read_text(encoding="utf-8").splitlines())) >= BUDGET and rel not in EXCEPTIONS}
        self.assertEqual(over, {}, f"Scripts >= {BUDGET} lines without a recorded exception: {over}")

    def test_exceptions_are_not_stale(self):
        live = {rel for rel, _ in _scripts()}
        self.assertEqual(sorted(set(EXCEPTIONS) - live), [])

    def test_diagnose_py_keeps_headroom(self):
        n = len((REPO / "system-diagnostics/scripts/diagnose.py").read_text(encoding="utf-8").splitlines())
        self.assertLessEqual(n, BUDGET - 30)


if __name__ == "__main__":
    unittest.main()
